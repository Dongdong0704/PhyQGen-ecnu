import json

import pytest

from agents.model_gateway import RenderedResponseError
from agents.planner import _unpack_question


@pytest.fixture
def choice_plan():
    return {
        "question_stem": "质量为 2 kg 的小车受到 4 N 的合力，求加速度。",
        "options": {"D": "4 m/s²", "C": "3 m/s²", "B": "2 m/s²", "A": "1 m/s²"},
        "answer": " b ",
        "explanation": "根据 a = F/m 计算。",
    }


def test_single_choice_draft_normalizes_options_and_answer(choice_plan, generation_params):
    draft = _unpack_question(choice_plan, {**generation_params, "question_type": "single_choice"})

    assert draft["title"] == "牛顿第二定律练习题"
    assert draft["content"] == choice_plan["question_stem"]
    assert draft["answer"] == "B"
    assert list(json.loads(draft["options"]).items()) == sorted(choice_plan["options"].items())


def test_multiple_choice_answer_normalizes_separators(choice_plan, generation_params):
    choice_plan["answer"] = "a、c"

    draft = _unpack_question(choice_plan, {**generation_params, "question_type": "multiple_choice"})

    assert draft["answer"] == "AC"


@pytest.mark.parametrize(
    "question_type, answer",
    [("single_choice", "AB"), ("single_choice", "E"), ("multiple_choice", "A"), ("multiple_choice", "AA")],
)
def test_choice_draft_rejects_invalid_answer(choice_plan, generation_params, question_type, answer):
    choice_plan["answer"] = answer

    with pytest.raises(RenderedResponseError, match="有效且不重复"):
        _unpack_question(choice_plan, {**generation_params, "question_type": question_type})


@pytest.mark.parametrize("invalid_value", ["", "1 m/s²"])
def test_choice_draft_rejects_blank_or_duplicate_options(choice_plan, generation_params, invalid_value):
    choice_plan["options"]["B"] = invalid_value

    with pytest.raises(RenderedResponseError, match="空白或重复"):
        _unpack_question(choice_plan, {**generation_params, "question_type": "single_choice"})


def test_draft_rejects_missing_explanation(choice_plan, generation_params):
    del choice_plan["explanation"]

    with pytest.raises(RenderedResponseError, match="题干、答案或解析不完整"):
        _unpack_question(choice_plan, generation_params)
