"""Private question bank, revision history and teacher confirmation."""

import base64
import binascii
import io
import re
from datetime import datetime, timezone
from html import escape
from urllib.parse import quote
import warnings
from collections import Counter

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, Field

from accounts import Teacher
from storage import db, decode, encode, now


router = APIRouter(prefix="/v1")
CONTENT_FIELDS = ("title", "content", "options", "answer", "explanation", "illustration_url")
CHOICE_TYPES = {"single_choice", "multiple_choice"}
IMAGE_TYPES = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP", "gif": "GIF", "bmp": "BMP"}
BUILTIN_IMAGES = {"/illustrations/newton.svg", "/illustrations/fall.svg", "/illustrations/circuit.svg"}


def version_snapshot(question, source):
    return {
        **{key: question[key] for key in CONTENT_FIELDS},
        "version": question["version"],
        "created_at": question["updated_at"],
        "source": source,
    }


def insert_question(conn, question):
    cursor = conn.execute("INSERT INTO questions (user_id, payload) VALUES (?, '')", (question["user_id"],))
    question["id"] = cursor.lastrowid
    write_question(conn, question)
    return question


def own_question(conn, user_id, question_id):
    row = conn.execute("SELECT payload FROM questions WHERE user_id=? AND id=?", (user_id, question_id)).fetchone()
    if row is None:
        raise HTTPException(404, "题目不存在，或不属于当前教师")
    return decode(row[0])


def write_question(conn, question):
    conn.execute("UPDATE questions SET payload=? WHERE id=?", (encode(question), question["id"]))


def parse_options(value):
    try:
        options = value if isinstance(value, dict) else decode(value or "{}")
    except (TypeError, ValueError):
        return None
    if isinstance(options, dict) and all(isinstance(option, str) for option in options.values()):
        return options
    return None


def list_questions(conn, user_id):
    rows = conn.execute("SELECT payload FROM questions WHERE user_id=? ORDER BY id DESC", (user_id,))
    return [decode(row[0]) for row in rows]


def validate_illustration(value):
    if not value or value in BUILTIN_IMAGES:
        return
    header, separator, content = value.partition(",")
    prefix = "data:image/"
    format_name = header.removeprefix(prefix).removesuffix(";base64")
    if not separator or header != f"{prefix}{format_name};base64" or format_name not in IMAGE_TYPES:
        raise HTTPException(422, "请上传 PNG、JPEG、WebP、GIF 或 BMP 格式的图片")
    try:
        raw_image = base64.b64decode(content, validate=True)
        if len(raw_image) > 5 * 1024 * 1024:
            raise HTTPException(422, "配图大小不能超过5 MB")
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw_image)) as image:
                if image.format != IMAGE_TYPES[format_name] or image.width * image.height > 20_000_000:
                    raise ValueError("invalid image type or size")
                image.verify()
    except (OSError, ValueError, SyntaxError, binascii.Error, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, "图片无法预览，请重新上传") from None


class Revision(BaseModel):
    version: int = Field(ge=1)


class DraftPatch(Revision):
    title: str = Field(max_length=300)
    content: str = Field(max_length=50_000)
    options: str | None = Field(default=None, max_length=50_000)
    answer: str = Field(max_length=50_000)
    explanation: str = Field(max_length=50_000)
    illustration_url: str | None = Field(default=None, max_length=7_000_100)


class RatingPatch(BaseModel):
    rating: int = Field(ge=0, le=5)
    comment: str = Field(default="", max_length=10_000)


class ExportSelection(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)


class PdfExportSelection(ExportSelection):
    """Options for printing one or more confirmed questions as a PDF paper."""

    title: str = Field(default="物理习题试卷", min_length=1, max_length=100)
    include_answers: bool = False


def check_version(question, version):
    if question["version"] != version:
        raise HTTPException(409, "题目已更新，请刷新后操作")


def is_confirmed(question):
    return question["teacher_status"] == "confirmed" and any(
        item["version"] == question["version"] for item in question["confirmations"]
    )


def _confirmed_selection(conn, user_id, ids):
    """Load a de-duplicated, ordered selection and enforce confirmation status."""
    selected_questions = [
        own_question(conn, user_id, question_id)
        for question_id in dict.fromkeys(ids)
    ]
    if not all(map(is_confirmed, selected_questions)):
        raise HTTPException(409, "只能导出当前版本已由教师确认的题目")
    return selected_questions


def _pdf_text(value):
    """Convert stored markdown-ish text to safe, readable PDF paragraph text."""
    text = str(value or "")
    text = re.sub(r"```(?:text|markdown)?\s*", "", text, flags=re.IGNORECASE)
    text = text.replace("```", "")
    text = re.sub(r"\*{1,3}|_{1,3}|`", "", text)
    # ReportLab Paragraph uses <br/> for line breaks. Escape user content first.
    return escape(text).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br/>")


def _render_pdf(questions, title, include_answers=False):
    """Render a clean A4 paper with a separate answer key when requested."""
    try:
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.platypus import (
            Image as ReportLabImage,
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
        )
    except ImportError as exc:  # pragma: no cover - deployment configuration issue
        raise HTTPException(503, "PDF 导出依赖未安装，请运行 pip install -r requirements.txt") from exc

    # STSong-Light is a built-in CID font in ReportLab and supports Chinese text
    # without relying on a machine-specific font file.
    font_name = "STSong-Light"
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
    except Exception:  # pragma: no cover - unusual ReportLab build
        font_name = "Helvetica"

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PaperTitle", parent=styles["Title"], fontName=font_name,
        fontSize=18, leading=24, alignment=TA_CENTER, spaceAfter=8,
    )
    subtitle_style = ParagraphStyle(
        "PaperSubtitle", parent=styles["Normal"], fontName=font_name,
        fontSize=9, leading=13, alignment=TA_CENTER, textColor="#666666",
        spaceAfter=15,
    )
    heading_style = ParagraphStyle(
        "QuestionHeading", parent=styles["Heading3"], fontName=font_name,
        fontSize=12, leading=18, spaceBefore=7, spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "QuestionBody", parent=styles["BodyText"], fontName=font_name,
        fontSize=10.5, leading=18, spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        "QuestionMeta", parent=body_style, fontSize=9, leading=14,
        textColor="#555555", spaceAfter=8,
    )
    answer_style = ParagraphStyle(
        "Answer", parent=body_style, fontSize=10, leading=16,
    )

    def illustration_flowable(value):
        """Convert an uploaded data URI into a bounded PDF image flowable."""
        if not isinstance(value, str) or not value.startswith("data:image/"):
            return None
        _header, separator, encoded = value.partition(",")
        if not separator:
            return None
        try:
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(raw)) as source:
                image = source.convert("RGB")
                width, height = image.size
                if not width or not height:
                    return None
                image_buffer = io.BytesIO()
                image.save(image_buffer, format="PNG")
            image_buffer.seek(0)
            max_width, max_height = 160 * mm, 80 * mm
            scale = min(1, max_width / width, max_height / height)
            return ReportLabImage(
                image_buffer,
                width=width * scale,
                height=height * scale,
            )
        except (OSError, ValueError, binascii.Error):
            return None

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title=title, author="PhyQGen",
    )
    story = [
        Paragraph(_pdf_text(title), title_style),
        Paragraph(
            _pdf_text(f"共 {len(questions)} 题 · 生成时间 {datetime.now(timezone.utc).astimezone().strftime('%Y-%m-%d %H:%M')}"),
            subtitle_style,
        ),
    ]
    labels = {
        "single_choice": "单选题", "multiple_choice": "多选题",
        "fill_blank": "填空题", "short_answer": "简答题",
    }
    for index, question in enumerate(questions, 1):
        qtype = labels.get(question.get("question_type"), question.get("question_type") or "")
        story.append(Paragraph(_pdf_text(f"{index}. {question.get('title') or '未命名习题'}"), heading_style))
        story.append(Paragraph(_pdf_text(
            f"{qtype} · {question.get('grade') or ''} · {question.get('knowledge_point') or ''}"
            f" · 难度 {question.get('difficulty') or ''}"
        ), meta_style))
        story.append(Paragraph(_pdf_text(question.get("content")), body_style))
        options = parse_options(question.get("options"))
        if options:
            for key, value in options.items():
                story.append(Paragraph(_pdf_text(f"{key}. {value}"), body_style))
        if question.get("illustration_url"):
            illustration = illustration_flowable(question["illustration_url"])
            if illustration is not None:
                story.extend([Spacer(1, 2 * mm), illustration])
            else:
                story.append(Paragraph("（本题含配图，请在题库预览中查看）", meta_style))
        story.append(Spacer(1, 5 * mm))
    if include_answers:
        story.append(PageBreak())
        story.append(Paragraph("参考答案与解析", title_style))
        for index, question in enumerate(questions, 1):
            story.append(Paragraph(_pdf_text(f"{index}. {question.get('title') or '未命名习题'}"), heading_style))
            story.append(Paragraph(_pdf_text(f"答案：{question.get('answer') or ''}"), answer_style))
            story.append(Paragraph(_pdf_text(f"解析：{question.get('explanation') or ''}"), answer_style))
    doc.build(story)
    return buffer.getvalue()


@router.get("/questions")
def questions(user: Teacher):
    with db() as conn:
        return list_questions(conn, user["id"])


@router.post("/questions/export")
def export_questions(selection: ExportSelection, user: Teacher):
    with db() as conn:
        conn.execute("BEGIN")
        selected_questions = [own_question(conn, user["id"], question_id) for question_id in dict.fromkeys(selection.ids)]
    if not all(map(is_confirmed, selected_questions)):
        raise HTTPException(409, "只能导出当前版本已由教师确认的题目")
    return selected_questions


@router.post("/questions/export/pdf")
def export_questions_pdf(selection: PdfExportSelection, user: Teacher):
    """Export selected confirmed questions as a downloadable PDF paper.

    The same endpoint handles one-question exports and multi-question papers.
    Answers and explanations are placed on a separate page only when
    ``include_answers`` is enabled, so the default output is ready to hand to
    students.
    """
    with db() as conn:
        selected_questions = _confirmed_selection(conn, user["id"], selection.ids)
    title = selection.title.strip() or "物理习题试卷"
    pdf = _render_pdf(selected_questions, title, selection.include_answers)
    filename = f"{title}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=PhyQGen-paper.pdf; filename*=UTF-8''{quote(filename, safe='')}",
            "Cache-Control": "no-store",
        },
    )


@router.get("/questions/{question_id}")
def question_detail(question_id: int, user: Teacher):
    with db() as conn:
        return own_question(conn, user["id"], question_id)


@router.patch("/questions/{question_id}")
def edit_question(question_id: int, patch: DraftPatch, user: Teacher):
    if patch.options and parse_options(patch.options) is None:
        raise HTTPException(422, "选项须为 JSON 对象，且每个选项的内容须为文本")
    if "illustration_url" in patch.model_fields_set:
        validate_illustration(patch.illustration_url)
    with db(write=True) as conn:
        question = own_question(conn, user["id"], question_id)
        check_version(question, patch.version)
        question.update(patch.model_dump(exclude={"version"}, exclude_unset=True))
        question.update(version=patch.version + 1, teacher_status="pending", updated_at=now())
        question["versions"].append(version_snapshot(question, "teacher"))
        write_question(conn, question)
    return question


def _validate_question_for_confirmation(question):
    """Check required fields, choice options, and the illustration before confirmation."""
    for field, label in (
        ("title", "标题"), ("content", "题干"), ("answer", "答案"), ("explanation", "解析"),
    ):
        if not question[field].strip():
            raise HTTPException(422, f"请先补全{label}")
    if question["question_type"] in CHOICE_TYPES:
        choices = parse_options(question["options"])
        if (
            not choices
            or len(choices) < 2
            or any(not option.strip() for option in choices.values())
        ):
            raise HTTPException(422, "请补全选择题选项")
    if question["require_illustration"] and not question["illustration_url"]:
        raise HTTPException(422, "此题要求配图，请先补充可预览的图片")
    validate_illustration(question["illustration_url"])


@router.post("/questions/{question_id}/confirm")
def confirm_question(question_id: int, revision: Revision, user: Teacher):
    with db(write=True) as conn:
        question = own_question(conn, user["id"], question_id)
        check_version(question, revision.version)
        if is_confirmed(question):
            return question
        _validate_question_for_confirmation(question)
        confirmed_at = now()
        question["confirmations"].append({
            "version": question["version"],
            "teacher_id": user["id"],
            "teacher_name": user["username"],
            "confirmed_at": confirmed_at,
        })
        question.update(teacher_status="confirmed", updated_at=confirmed_at)
        write_question(conn, question)
    return question


@router.post("/questions/{question_id}/rating")
def rate_question(question_id: int, patch: RatingPatch, user: Teacher):
    with db(write=True) as conn:
        question = own_question(conn, user["id"], question_id)
        question.update(patch.model_dump())
        write_question(conn, question)
    return question


@router.delete("/questions/{question_id}")
def delete_question(question_id: int, user: Teacher):
    with db(write=True) as conn:
        own_question(conn, user["id"], question_id)
        conn.execute("DELETE FROM questions WHERE id=? AND user_id=?", (question_id, user["id"]))
    return {}


@router.get("/overview/stats")
def overview_stats(user: Teacher):
    with db() as conn:
        conn.execute("BEGIN")
        own_questions = list_questions(conn, user["id"])
        task_count = conn.execute("SELECT COUNT(*) FROM tasks WHERE user_id=?", (user["id"],)).fetchone()[0]
    confirmed_count = sum(map(is_confirmed, own_questions))
    return {
        "total_questions": len(own_questions),
        "pending_questions": len(own_questions) - confirmed_count,
        "confirmed_questions": confirmed_count,
        "total_tasks": task_count,
        "recent_questions": own_questions[:5],
        **{
            f"questions_by_{field}": dict(Counter(str(q[source] or "未评分") for q in own_questions))
            for field, source in (
                ("type", "question_type"), ("bloom", "bloom_level"), ("grade", "grade"),
                ("knowledge", "knowledge_point"), ("rating", "rating"),
            )
        },
    }
