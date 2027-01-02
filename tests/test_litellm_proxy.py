"""실제 LiteLLM proxy를 띄워, 클라이언트와 LLM 양쪽에 원문이 가지 않는지 본다."""

import json
from itertools import pairwise

import pytest

from garim import mask

pytest.importorskip("litellm", reason="pip install 'garim[litellm]'")

from bench.litellm_proxy import ANSWER, ARGUMENTS, EMAIL, GARIM, PHONE, chat_times, running_proxy

MESSAGES = [{"role": "user", "content": ANSWER}]
# 경로와 모델의 조합마다 LiteLLM이 응답을 만드는 길이 다르다.
REQUESTS = {
    "chat": ("/v1/chat/completions", {"model": "chat", "messages": MESSAGES}),
    "chat-from-anthropic": ("/v1/chat/completions", {"model": "claude", "messages": MESSAGES}),
    "completions": ("/v1/completions", {"model": "text", "prompt": ANSWER}),
    "messages": ("/v1/messages", {"model": "claude", "messages": MESSAGES, "max_tokens": 9}),
    "messages-from-chat": (
        "/v1/messages",
        {"model": "vllm", "messages": MESSAGES, "max_tokens": 9},
    ),
    "responses": ("/v1/responses", {"model": "chat", "input": ANSWER}),
    "responses-from-anthropic": ("/v1/responses", {"model": "claude", "input": ANSWER}),
}


@pytest.fixture(scope="module")
def proxy():
    with running_proxy(GARIM) as running:
        yield running


def strings(node, key=""):
    """응답에 든 (칸 이름, 글)."""
    if isinstance(node, dict):
        for name, value in node.items():
            yield from strings(value, name)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value, key)
    elif isinstance(node, str):
        yield key, node


def events(body):
    lines = [line.removeprefix("data: ") for line in body.splitlines()]
    return [json.loads(line) for line in lines if line.startswith("{")]


def assert_hidden(node):
    for key, text in strings(node):
        assert PHONE not in text, key
        assert EMAIL not in text, key


@pytest.mark.parametrize("name", REQUESTS)
def test_response_is_masked(proxy, name):
    client, _ = proxy
    path, body = REQUESTS[name]
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    assert_hidden(response.json())
    assert mask(ANSWER).text in [text for _, text in strings(response.json())]


@pytest.mark.parametrize("name", REQUESTS)
def test_stream_is_masked_piece_by_piece(proxy, name):
    client, _ = proxy
    path, body = REQUESTS[name]
    response = client.post(path, json={**body, "stream": True})
    assert response.status_code == 200, response.text
    received = events(response.text)
    assert_hidden(received)

    # 조각을 이어 붙인 글이 한 번에 가린 글과 같으면, 조각에 나뉘어 샌 글자도 없다.
    joined = {}
    for event in received:
        field = event.get("type", "")
        for key, text in strings(event.get("delta", event.get("choices", []))):
            joined[field, key] = joined.get((field, key), "") + text
    whole = list(joined.values())
    assert mask(ANSWER).text in whole
    if name != "completions":
        assert mask(ARGUMENTS).text in whole


@pytest.mark.parametrize("name", REQUESTS)
def test_llm_receives_masked_input(proxy, name):
    client, received = proxy
    path, body = REQUESTS[name]
    received.clear()
    client.post(path, json=body)
    assert len(received) == 1
    assert_hidden(received)
    assert mask(ANSWER).text in [text for _, text in strings(received)]


def test_answer_keeps_streaming(proxy):
    """답변을 모았다 내보내면 첫 글이 마지막 글과 함께 나온다."""
    client, _ = proxy
    first, last = chat_times(client)
    assert first < last / 2


def test_broken_stream_does_not_release_held_text(proxy):
    client, _ = proxy
    body = {"model": "broken", "messages": MESSAGES, "stream": True}
    response = client.post("/v1/chat/completions", json=body)
    assert "번호 " in response.text
    assert all(PHONE[:cut] not in response.text for cut in range(3, len(PHONE)))


def test_events_of_a_responses_stream_stay_numbered(proxy):
    client, _ = proxy
    path, body = REQUESTS["responses-from-anthropic"]
    numbers = [
        event["sequence_number"]
        for event in events(client.post(path, json={**body, "stream": True}).text)
        if "sequence_number" in event
    ]
    assert all(before < after for before, after in pairwise(numbers))


def test_admin_test_page_shows_masked_text(proxy):
    client, _ = proxy
    body = {"guardrail_name": "under-test", "text": ANSWER}
    response = client.post("/guardrails/apply_guardrail", json=body)
    assert response.json()["response_text"] == mask(ANSWER).text
