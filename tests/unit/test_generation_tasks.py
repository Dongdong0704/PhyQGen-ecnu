import pytest
from pydantic import ValidationError

from tasks import GenerationParams, finalize_status


@pytest.mark.parametrize(
    "count, error_type",
    [
        pytest.param(0, "greater_than_equal", id="EC-BVA-01"),
        pytest.param(1, None, id="EC-BVA-02"),
        pytest.param(2, None, id="EC-BVA-03"),
        pytest.param(3, None, id="EC-BVA-04"),
        pytest.param(4, None, id="EC-BVA-05"),
        pytest.param(5, None, id="EC-BVA-06"),
        pytest.param(6, "less_than_equal", id="EC-BVA-07"),
        pytest.param(-1, "greater_than_equal", id="EC-BVA-08"),
        pytest.param(9, "less_than_equal", id="EC-BVA-09"),
        pytest.param("3", "int_type", id="EC-BVA-10"),
        pytest.param(3.0, "int_type", id="EC-BVA-11"),
        pytest.param(True, "int_type", id="EC-BVA-12"),
        pytest.param(None, "int_type", id="EC-BVA-13"),
    ],
)
def test_generation_count(generation_params, count, error_type):
    generation_params["count"] = count

    if error_type is None:
        assert GenerationParams.model_validate(generation_params).count == count
    else:
        with pytest.raises(ValidationError) as exc:
            GenerationParams.model_validate(generation_params)
        assert [(error["loc"], error["type"]) for error in exc.value.errors()] == [
            (("count",), error_type)
        ]


def test_count_is_required(generation_params):
    del generation_params["count"]

    with pytest.raises(ValidationError) as exc:
        GenerationParams.model_validate(generation_params)

    assert [(error["loc"], error["type"]) for error in exc.value.errors()] == [
        (("count",), "missing")
    ]


@pytest.mark.parametrize(
    "results, progress, completed, stage, has_error",
    [
        pytest.param([("draft", 100), ("pending", 0)], 50, False, "正在生成", False, id="pending"),
        pytest.param([("draft", 100), ("running", 35)], 67, False, "正在生成", False, id="running"),
        pytest.param([("draft", 100), ("draft", 100)], 100, True, "草稿已暂存，待教师审核", False, id="success"),
        pytest.param([("draft", 100), ("failed", 100)], 100, True, "部分完成", True, id="partial"),
        pytest.param([("failed", 100), ("failed", 100)], 100, True, "生成失败", True, id="failed"),
    ],
)
def test_batch_status(results, progress, completed, stage, has_error):
    task = {"items": [{"status": status, "progress": percent} for status, percent in results]}

    finalize_status(task)

    assert task["progress"] == progress
    assert task["completed"] is completed
    assert task["stage"] == stage
    assert bool(task.get("error")) is has_error
