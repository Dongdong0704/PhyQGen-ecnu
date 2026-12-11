import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import storage
from agents import settings, workflow
from main import app


TASKS = "/api/v1/generation/tasks"
QUESTIONS = "/api/v1/questions"
PLAN = {
    "title": "小车的加速度",
    "question_stem": "质量为 2 kg 的小车受到 4 N 的合力，求加速度。",
    "options": None,
    "answer": "2 m/s²",
    "explanation": "由牛顿第二定律得 a = F/m = 4/2 = 2 m/s²。",
    "illustration_plan": None,
}
FEEDBACK = "请指出加速度方向与合力方向相同。"
REVISED_EXPLANATION = PLAN["explanation"] + "方向与合力方向相同。"


@pytest.fixture
def teacher_client(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.delenv("PHYQGEN_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("PHYQGEN_DEMO", raising=False)
    with TestClient(app) as client:
        credentials = {"username": "physics-teacher", "password": "test-password"}
        response = client.post("/api/v1/auth/register", json=credentials)
        assert response.status_code == 201, response.text
        token = response.json()["data"]["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"

        for role in ("planner", "text_reviewer"):
            response = client.put(
                f"/api/v1/profile/model-settings/{role}",
                json={"base_url": "http://127.0.0.1:9000/v1", "model": role},
            )
            assert response.status_code == 200, response.text

        yield client


@pytest.fixture
def fake_model(monkeypatch):
    calls = []
    replies = iter(
        [
            ("planner", PLAN),
            ("text_reviewer", {"is_passed": False, "revision_feedback": FEEDBACK}),
            ("planner", {**PLAN, "explanation": REVISED_EXPLANATION}),
            ("text_reviewer", {"is_passed": True, "revision_feedback": None}),
        ]
    )

    def reply(request):
        assert request.method == "POST"
        assert request.url.path == "/v1/chat/completions"
        expected_model, output = next(replies)
        body = json.loads(request.content)
        assert body["model"] == expected_model
        calls.append(json.loads(body["messages"][1]["content"]))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(output, ensure_ascii=False)}}]},
        )

    transport = httpx.MockTransport(reply)
    monkeypatch.setattr(workflow, "model_client", lambda: httpx.AsyncClient(transport=transport))
    return calls


def wait_for_batch(client, task_id):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.get(f"{TASKS}/{task_id}")
        assert response.status_code == 200, response.text
        task = response.json()
        if task["completed"]:
            return task
        time.sleep(0.02)

    pytest.fail(f"批次 {task_id} 在 10 秒内未完成。最后响应为 {response.text}")


@pytest.mark.e2e
def test_teacher_generates_revises_confirms_and_exports(teacher_client, generation_params, fake_model):
    client = teacher_client

    # E2E-01: start generation, review and revise the draft, then persist it.
    created = client.post(TASKS, json=generation_params)
    assert created.status_code == 201, created.text
    task = wait_for_batch(client, created.json()["id"])
    assert task["progress"] == 100
    assert len(task["items"]) == 1
    item = task["items"][0]
    assert item["status"] == "draft", item
    assert item["attempt"] == 2
    assert len(fake_model) == 4
    assert fake_model[2]["文本审核修改意见"] == FEEDBACK
    assert fake_model[3]["待审题目"]["explanation"] == REVISED_EXPLANATION

    question_id = item["question_id"]
    question_url = f"{QUESTIONS}/{question_id}"
    detail = client.get(question_url)
    assert detail.status_code == 200, detail.text
    draft = detail.json()
    assert draft["task_id"] == task["id"]
    assert draft["teacher_status"] == "pending"
    assert draft["version"] == 1
    assert draft["explanation"] == REVISED_EXPLANATION

    # Alternative paths: export is blocked before confirmation and after an edit.
    selection = {"ids": [question_id]}
    assert client.post(f"{QUESTIONS}/export", json=selection).status_code == 409

    confirmed = client.post(f"{question_url}/confirm", json={"version": 1})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["teacher_status"] == "confirmed"

    revised_title = "水平面上小车的加速度"
    edited = client.patch(
        question_url,
        json={
            "version": 1,
            "title": revised_title,
            **{field: draft[field] for field in ("content", "answer", "explanation")},
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2
    assert edited.json()["teacher_status"] == "pending"
    assert client.post(f"{QUESTIONS}/export", json=selection).status_code == 409
    assert client.post(f"{question_url}/confirm", json={"version": 1}).status_code == 409

    confirmed = client.post(f"{question_url}/confirm", json={"version": 2})
    assert confirmed.status_code == 200, confirmed.text
    assert [entry["version"] for entry in confirmed.json()["confirmations"]] == [1, 2]

    exported = client.post(f"{QUESTIONS}/export", json=selection)
    assert exported.status_code == 200, exported.text
    assert [
        (question["id"], question["version"], question["title"], question["answer"], question["explanation"])
        for question in exported.json()
    ] == [(question_id, 2, revised_title, PLAN["answer"], REVISED_EXPLANATION)]


@pytest.mark.e2e
def test_invalid_count_is_rejected_before_creating_batch(teacher_client, generation_params, fake_model):
    response = teacher_client.post(TASKS, json={**generation_params, "count": 6})

    assert response.status_code == 422
    assert response.json() == {"detail": "请检查生成数量的格式和长度"}
    history = teacher_client.get(TASKS)
    assert history.status_code == 200
    assert history.json() == []
    assert fake_model == []
