import pytest


@pytest.fixture
def generation_params():
    return {
        "knowledge_point": "牛顿第二定律",
        "grade": "高一",
        "question_type": "short_answer",
        "bloom_level": "apply",
        "difficulty": "基础",
        "count": 1,
        "use_kb": False,
    }
