import asyncio

import httpx
import pytest

from agents.model_gateway import GenerationError, RenderedResponseError, chat


CONFIG = {"base_url": "http://127.0.0.1:9000/v1", "model": "fake-model"}


def model_chat(respond):
    async def call():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await chat(client, CONFIG, "system", "user", timeout=1)

    return asyncio.run(call())


@pytest.mark.parametrize(
    "status, message",
    [
        (401, "拒绝请求"),
        (429, "调用受限"),
        (422, "未接受请求"),
        (504, "报告超时"),
        (503, "暂时无法提供数据"),
    ],
)
def test_provider_status_maps_to_generation_error(status, message):
    with pytest.raises(GenerationError, match=message):
        model_chat(lambda request: httpx.Response(status))


@pytest.mark.parametrize(
    "body, message",
    [
        (b"<html></html>", "没有返回有效 JSON"),
        (b"[]", "JSON 结构不正确"),
        (b'{"choices":[]}', "未返回可用的文本结果"),
        (b'{"choices":[{"message":{"content":" "}}]}', "未返回可用的文本结果"),
    ],
)
def test_unusable_response_is_rejected(body, message):
    with pytest.raises(RenderedResponseError, match=message):
        model_chat(lambda request: httpx.Response(200, content=body))


def test_chat_combines_text_blocks_in_order():
    body = {
        "choices": [
            {
                "message": {
                    "content": [
                        {"type": "text", "text": " 牛顿"},
                        {"type": "metadata"},
                        {"type": "text", "text": "第二定律 "},
                    ]
                }
            }
        ]
    }

    assert model_chat(lambda request: httpx.Response(200, json=body)) == "牛顿第二定律"
