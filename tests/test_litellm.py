"""LiteLLM 가드레일이 입력, 응답, 스트림을 형태를 지키며 가리는지 본다. proxy는 띄우지 않는다."""

import asyncio
import json
import subprocess
import sys
from random import Random

import pytest

from garim import Kind, Policy, mask
from tests.fakes import secret
from tests.splits import random_splits
from tests.texts import random_text

pytest.importorskip("litellm", reason="pip install 'garim[litellm]'")

from litellm.exceptions import GuardrailRaisedException
from litellm.llms.openai.responses.transformation import OpenAIResponsesAPIConfig
from litellm.proxy.types_utils.utils import get_instance_fn
from litellm.types.utils import (
    ModelResponse,
    ModelResponseStream,
    TextCompletionResponse,
    Usage,
)

from garim.litellm import GarimGuardrail

PHONE = "010-0000-0000"
EMAIL = "user@example.com"
WORD = "hello"  # 이메일 아이디일 수 있어 끝까지 붙잡는 글
TEXT = f"안녕하세요. 연락처는 {PHONE}이고 메일은 {EMAIL}입니다. call {PHONE} or {EMAIL} {WORD}"
ARGUMENTS = json.dumps({"to": EMAIL, "text": f"번호\n{PHONE}", "count": 3}, ensure_ascii=False)
MODES = ["pre_call", "post_call"]


def guardrail(cls=GarimGuardrail, **params):
    return cls(**{"guardrail_name": "garim", "event_hook": MODES, "default_on": True, **params})


def pre_call(data, cls=GarimGuardrail):
    hook = guardrail(cls).async_pre_call_hook(None, None, data, "completion")
    return asyncio.run(hook)


def post_call(response):
    return asyncio.run(guardrail().async_post_call_success_hook({}, None, response))


def stream(items, error=None):
    """가드레일을 거친 조각들. `error`를 주면 모두 보낸 뒤에 일으킨다."""
    received = []

    async def upstream():
        for item in items:
            yield item
        if error is not None:
            raise error

    async def consume():
        hook = guardrail().async_post_call_streaming_iterator_hook(None, upstream(), {})
        async for item in hook:
            received.append(item)

    if error is None:
        asyncio.run(consume())
    else:
        with pytest.raises(type(error)):
            asyncio.run(consume())
    return received


# 설정


def test_garim_does_not_import_litellm():
    code = "import sys, garim; sys.exit('litellm' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_proxy_finds_the_class_by_its_dotted_path(tmp_path):
    path = "garim.litellm.GarimGuardrail"
    assert get_instance_fn(path, str(tmp_path / "config.yaml")) is GarimGuardrail


@pytest.mark.parametrize(
    "params",
    [
        {"event_hook": "during_call"},
        {"event_hook": []},
        {"event_hook": ["pre_call", "logging_only"]},
        {"run_in_parallel": True},
        {"scan_raw_request": True},
    ],
)
def test_settings_that_would_skip_masking_stop_the_proxy(params):
    """LiteLLM은 ValueError와 TypeError면 가드레일만 빼고 뜬다. 그러면 모든 글이 그대로 나간다."""
    with pytest.raises(RuntimeError):
        guardrail(**params)


def test_subclass_changes_the_policy():
    class PhoneOnly(GarimGuardrail):
        policy = Policy(kinds={Kind.PHONE})

    data = pre_call({"messages": [{"role": "user", "content": f"{PHONE} {EMAIL}"}]}, PhoneOnly)
    assert data["messages"][0]["content"] == f"[전화번호] {EMAIL}"


def test_apply_guardrail_masks_texts():
    """관리 화면의 가드레일 시험이 부르는 길."""
    inputs = {"texts": [TEXT], "images": ["https://example.com/a.png"]}
    result = asyncio.run(guardrail().apply_guardrail(inputs, {}, "request"))
    assert result == {**inputs, "texts": [mask(TEXT).text]}


# 입력


@pytest.mark.parametrize(
    "data",
    [
        {"messages": [{"role": "user", "content": TEXT}]},
        {"messages": [{"role": "user", "content": [{"type": "text", "text": TEXT}]}]},
        {"messages": [{"role": "tool", "tool_call_id": "call_1", "content": TEXT}]},
        {"messages": [{"role": "assistant", "reasoning_content": TEXT, "content": None}]},
        {"system": TEXT},
        {"system": [{"type": "text", "text": TEXT, "cache_control": {"type": "ephemeral"}}]},
        {"messages": [{"role": "user", "content": [{"type": "tool_result", "content": TEXT}]}]},
        {"prompt": TEXT, "suffix": TEXT},
        {"prompt": [TEXT, TEXT]},
        {"input": TEXT, "instructions": TEXT},
        {"input": [{"type": "message", "content": [{"type": "input_text", "text": TEXT}]}]},
        {"input": [{"type": "function_call_output", "call_id": "call_1", "output": TEXT}]},
        {"query": TEXT, "documents": [TEXT, {"text": TEXT}]},
        {
            "contents": [{"parts": [{"text": TEXT}]}],
            "systemInstruction": {"parts": [{"text": TEXT}]},
        },
        {"prediction": {"type": "content", "content": TEXT}},
    ],
)
def test_every_text_in_the_request_body_is_masked(data):
    expected = json.loads(json.dumps(data).replace(json.dumps(TEXT), json.dumps(mask(TEXT).text)))
    assert pre_call(data) == expected


def test_request_settings_and_binary_content_are_untouched():
    image = f"data:image/png;base64,{secret('aws_akia', Random(0))}"
    assert mask(image).text != image
    data = {
        "model": "chat",
        "api_key": "010-0000-0000",
        "metadata": {"note": PHONE},
        "user": EMAIL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image}},
                    {"type": "input_audio", "input_audio": {"data": PHONE, "format": "wav"}},
                    {"type": "image", "source": {"type": "base64", "data": PHONE}},
                    {"type": "thinking", "thinking": "생각", "signature": PHONE},
                ],
            },
            {"role": "tool", "tool_call_id": PHONE, "content": "확인"},
        ],
    }
    before = json.loads(json.dumps(data))
    assert pre_call(data) == before


def test_text_document_is_masked_though_it_sits_in_data():
    source = {"type": "text", "media_type": "text/plain", "data": TEXT}
    message = {"role": "user", "content": [{"type": "document", "source": source}]}
    pre_call({"messages": [message]})
    assert source["data"] == mask(TEXT).text


def test_text_that_only_looks_like_a_data_url_is_masked():
    data = pre_call({"messages": [{"role": "user", "content": f"data:{PHONE}"}]})
    assert data["messages"][0]["content"] == "data:[전화번호]"


def test_tool_arguments_in_the_request_stay_valid_json():
    call = {"id": "call_1", "type": "function", "function": {"name": "f", "arguments": ARGUMENTS}}
    pre_call({"messages": [{"role": "assistant", "tool_calls": [call]}]})
    masked = {"to": "[이메일]", "text": "번호\n[전화번호]", "count": 3}
    assert json.loads(call["function"]["arguments"]) == masked
    assert call["id"] == "call_1"


def test_tool_input_objects_are_masked_with_their_keys_as_context():
    account, card = "110000000001", 4111111111111111
    assert mask(account).text == account, "이름표가 없으면 가리지 않는 번호여야 한다"
    block = {"type": "tool_use", "id": "toolu_1", "name": "f"}
    block["input"] = {"계좌번호": account, "card": card, "id": PHONE, "count": 3}
    pre_call({"messages": [{"role": "assistant", "content": [block]}]})
    assert block["input"]["계좌번호"] == "[계좌번호]"
    assert block["input"]["card"] == "[카드번호]"
    assert block["input"]["id"] == "[전화번호]"
    assert block["input"]["count"] == 3


@pytest.mark.parametrize("field", ["prompt", "input"])
@pytest.mark.parametrize("tokens", [[123, 456], [[123, 456]], ["글", [123]]])
def test_token_ids_are_refused_because_they_cannot_be_read(field, tokens):
    with pytest.raises(GuardrailRaisedException):
        pre_call({field: tokens})


# 도구 호출 인자. 객체를 한 번에 가린 결과와 스트림의 결과가 같아야 한다.

CARD = 4111111111111111
TOOL_VALUES = [
    CARD,
    [CARD, CARD],
    -CARD,
    0.5,
    3,
    None,
    True,
    EMAIL,
    PHONE,
    f"a\n{PHONE}",
    "😀",
    '"\\',
    {},
]


def random_arguments(rng):
    """LLM이 쓸 수 있는 여러 표기의 JSON."""
    keys = ["card", "계좌번호", "to", PHONE, 'q"']
    value = {key: rng.choice(TOOL_VALUES) for key in rng.sample(keys, rng.randint(1, 5))}
    value["nested"] = [dict(value), rng.choice(TOOL_VALUES)]
    raw = json.dumps(value, ensure_ascii=rng.random() < 0.5, indent=rng.choice([None, 1]))
    return raw.replace("@", r"\u0040") if rng.random() < 0.5 else raw


@pytest.mark.parametrize("seed", range(300))
def test_tool_arguments_stay_valid_json_however_they_are_written_or_split(seed):
    rng = Random(seed)
    raw = random_arguments(rng)
    request = {"input": [{"type": "function_call", "arguments": raw}]}
    masked = pre_call(request)["input"][0]["arguments"]
    plain = json.dumps(json.loads(masked), ensure_ascii=False)
    assert PHONE not in plain
    assert EMAIL not in plain
    assert f" {CARD}" not in plain

    parts = [chunk(tool_calls=call(part)) for part in random_splits(raw, rng)]
    received = stream([*parts, chunk(finish="tool_calls")])
    assert joined(received, "arguments") == masked


def test_tool_arguments_keep_everything_that_is_not_masked():
    raw = r'{ "card":4111111111111111,"n" : 1.50, "s":"\ud83d\ude00 \" \\ \u0001 \/", "a":[]}'
    request = {"input": [{"type": "function_call", "arguments": raw}]}
    masked = pre_call(request)["input"][0]["arguments"]
    assert masked == raw.replace("4111111111111111", '"[카드번호]"').replace(r"\/", "/")


def test_every_way_to_write_a_character_gives_the_same_arguments():
    pem = "-----BEGIN PRIVATE KEY-----\nYWJj\nZGVm\nZ2hp\n-----END PRIVATE KEY-----"
    raw = json.dumps({"key": pem, "text": f'"{EMAIL}"\t{PHONE}'})
    inside = "".join(f"\\u{ord(char):04x}" for char in pem)
    spelled = raw.replace(json.dumps(pem)[1:-1], inside).replace(r"\"", r"\u0022")
    assert json.loads(spelled) == json.loads(raw)
    masked = []
    for arguments in (raw, spelled, raw.replace(r"\n", r"\u000a").replace(r"\t", r"\u0009")):
        request = {"input": [{"type": "function_call", "arguments": arguments}]}
        masked.append(json.loads(pre_call(request)["input"][0]["arguments"]))
    assert masked == [{"key": "[비밀값]", "text": '"[이메일]"\t[전화번호]'}] * 3


@pytest.mark.parametrize("parts", [["[한글]"], ["[", "한글]"], ["send [한글]"]])
def test_arguments_that_are_not_an_object_get_no_quotes(parts):
    received = stream([*(chunk(tool_calls=call(p)) for p in parts), chunk(finish="tool_calls")])
    assert joined(received, "arguments") == "".join(parts)


def test_korean_written_as_escapes_still_names_the_number():
    raw = json.dumps({"계좌번호": "110000000001"})
    assert "계좌" not in raw
    request = {"input": [{"type": "function_call", "arguments": raw}]}
    assert json.loads(pre_call(request)["input"][0]["arguments"]) == {"계좌번호": "[계좌번호]"}


def test_tool_arguments_keep_streaming():
    parts = [
        chunk(tool_calls=call(part)) for part in ['{"text": "', "안녕하세요. ", "반갑습니다. "]
    ]
    received = stream(parts)
    assert [joined([item], "arguments") for item in received[:3]] == [
        *('{"text": "', "안녕하세요. ", "반갑습니다. ")
    ]


# 한 번에 오는 응답


def test_chat_response_is_masked_in_every_text_field():
    message = {
        "role": "assistant",
        "content": TEXT,
        "reasoning_content": TEXT,
        "thinking_blocks": [{"type": "thinking", "thinking": TEXT, "signature": "c2ln"}],
        "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "f", "arguments": ARGUMENTS}}
        ],
        "function_call": {"name": "f", "arguments": ARGUMENTS},
    }
    logprobs = {"content": [{"token": PHONE, "logprob": -1.0, "top_logprobs": []}]}
    choices = [
        {"index": i, "message": message, "finish_reason": "tool_calls", "logprobs": logprobs}
        for i in range(2)
    ]
    usage = Usage(prompt_tokens=1, completion_tokens=2, total_tokens=3)
    response = post_call(ModelResponse(id="chatcmpl-1", choices=choices, usage=usage))

    dumped = response.model_dump_json()
    assert PHONE not in dumped
    assert EMAIL not in dumped
    for choice in response.choices:
        assert choice.message.content == mask(TEXT).text
        assert choice.message.reasoning_content == mask(TEXT).text
        assert choice.message.thinking_blocks[0]["thinking"] == mask(TEXT).text
        assert choice.message.thinking_blocks[0]["signature"] == "c2ln"
        assert choice.message.tool_calls[0].function.arguments == mask(ARGUMENTS).text
        assert choice.message.tool_calls[0].id == "call_1"
        assert choice.finish_reason == "tool_calls"
        assert choice.logprobs is None
    assert response.usage.total_tokens == 3


def test_text_completion_and_anthropic_responses_are_masked():
    completion = TextCompletionResponse(choices=[{"index": 0, "text": TEXT}])
    assert post_call(completion).choices[0].text == mask(TEXT).text
    message = {
        "id": "msg_1",
        "content": [
            {"type": "text", "text": TEXT},
            {"type": "tool_use", "id": "toolu_1", "name": "f", "input": {"to": EMAIL}},
        ],
    }
    content = post_call(message)["content"]
    assert content[0]["text"] == mask(TEXT).text
    assert content[1]["input"] == {"to": "[이메일]"}


@pytest.mark.parametrize("head", ["", "litellm_enc:bW9kZWxfaWQ6MQ==;"])
@pytest.mark.parametrize("wrap", [lambda block: [block], lambda block: block])
def test_plain_json_inside_encrypted_content_is_masked(head, wrap):
    """LiteLLM은 Anthropic의 생각을 Responses로 바꿀 때 이 칸에 평문으로 넣는다."""
    block = {"type": "thinking", "thinking": "계좌번호 110000000001", "signature": "c2ln"}
    item = {"type": "reasoning", "encrypted_content": head + json.dumps(wrap(block))}
    masked = post_call({"output": [item]})["output"][0]["encrypted_content"]
    assert masked.startswith(head)
    expected = {**block, "thinking": "계좌번호 [계좌번호]"}
    assert json.loads(masked.removeprefix(head)) == wrap(expected)


def test_encrypted_content_that_is_really_encrypted_is_untouched():
    token = f"gAAAA-{secret('aws_akia', Random(0))}"
    assert mask(token).text != token
    item = {"type": "reasoning", "encrypted_content": token}
    assert post_call({"output": [item]})["output"][0]["encrypted_content"] == token


# chat/completions와 completions 스트림


def chunk(index=0, finish=None, usage=None, **delta):
    choice = {"index": index, "delta": delta, "finish_reason": finish}
    return ModelResponseStream(
        id="chatcmpl-1", created=1, model="chat", choices=[choice], usage=usage
    )


def call(arguments, **first):
    """도구 호출 인자 조각. 첫 조각에만 id와 이름이 온다."""
    function = {"arguments": arguments, **({"name": "f"} if first else {})}
    return [{"index": 0, "type": "function", "function": function, **first}]


def joined(items, field, index=0):
    """클라이언트처럼 조각을 이어 붙인다."""
    parts = []
    for item in items:
        for choice in item.choices:
            if choice.index != index:
                continue
            if field == "arguments":
                calls = choice.delta.tool_calls or []
                parts += [c.function.arguments for c in calls]
            else:
                parts.append(getattr(choice.delta, field, None) or "")
    return "".join(parts)


@pytest.mark.parametrize("seed", range(100))
def test_chat_stream_equals_batch_however_it_is_split(seed):
    rng = Random(seed)
    queues = []
    for index in range(2):
        queues.append(
            [
                chunk(index, role="assistant", content=""),
                *(chunk(index, reasoning_content=p) for p in random_splits(TEXT, rng)),
                *(chunk(index, content=p) for p in random_splits(TEXT, rng)),
                chunk(index, tool_calls=call("", id="call_1")),
                *(chunk(index, tool_calls=call(p)) for p in random_splits(ARGUMENTS, rng)),
                chunk(index, finish="tool_calls"),
            ]
        )
    items = []
    while any(queues):
        items.append(rng.choice([queue for queue in queues if queue]).pop(0))

    received = stream(items)
    for index in range(2):
        assert joined(received, "reasoning_content", index) == mask(TEXT).text
        assert joined(received, "content", index) == mask(TEXT).text
        assert joined(received, "arguments", index) == mask(ARGUMENTS).text
        mine = [c for item in received for c in item.choices if c.index == index]
        assert [c.finish_reason for c in mine if c.finish_reason] == ["tool_calls"]
        assert mine[-1].finish_reason == "tool_calls", "끝났다는 조각 뒤에 글이 오면 안 된다"


@pytest.mark.parametrize(
    ("delta", "read"),
    [
        ({"tool_calls": call(WORD)}, lambda d: d.tool_calls[0].function.arguments),
        ({"function_call": {"arguments": WORD}}, lambda d: d.function_call.arguments),
        ({"refusal": WORD}, lambda d: d.refusal),
        ({"audio": {"transcript": WORD}}, lambda d: d.audio["transcript"]),
        (
            {"thinking_blocks": [{"type": "thinking", "thinking": WORD}]},
            lambda d: d.thinking_blocks[0]["thinking"],
        ),
        (
            {"provider_specific_fields": {"reasoningContent": {"text": WORD}}},
            lambda d: d.provider_specific_fields["reasoningContent"]["text"],
        ),
    ],
)
def test_held_text_comes_back_in_the_same_field_before_the_finish_chunk(delta, read):
    first, tail, finish = stream([chunk(**delta), chunk(finish="stop")])
    assert read(first.choices[0].delta) == ""
    assert read(tail.choices[0].delta) == WORD
    assert tail.choices[0].finish_reason is None
    assert finish.choices[0].finish_reason == "stop"
    json.loads(tail.model_dump_json())


def test_reasoning_ends_before_the_answer_starts():
    items = [chunk(reasoning_content="ends with word"), chunk(content="답"), chunk(finish="stop")]
    fields = []
    for item in stream(items):
        delta = item.choices[0].delta
        if getattr(delta, "reasoning_content", None):
            fields.append("reasoning")
        if delta.content:
            fields.append("content")
    assert fields == ["reasoning", "reasoning", "content"]


def test_plain_text_is_passed_on_before_the_next_chunk_is_read():
    read = []

    async def upstream():
        for part in ["안녕하세요. ", "연락처는 010-00", "00-0000", "입니다."]:
            read.append(part)
            yield chunk(content=part)

    async def first_text():
        hook = guardrail().async_post_call_streaming_iterator_hook(None, upstream(), {})
        async for item in hook:
            return item.choices[0].delta.content

    assert asyncio.run(first_text()) == "안녕하세요. "
    assert read == ["안녕하세요. "]


def test_chunks_without_text_keep_their_shape():
    usage = Usage(prompt_tokens=1, completion_tokens=2, total_tokens=3)
    empty = ModelResponseStream(id="chatcmpl-1", created=1, model="chat", choices=[], usage=usage)
    items = [
        chunk(role="assistant", content=""),
        chunk(),
        chunk(content=""),
        chunk(tool_calls=call("", id="call_1")),
        chunk(finish="stop"),
        chunk(usage=usage),
        empty,
    ]
    before = [item.model_dump_json() for item in items]
    assert [item.model_dump_json() for item in stream(items)] == before


def test_text_in_the_finish_chunk_is_masked_in_place():
    received = stream([chunk(content="번호 010-0000"), chunk(content="-0000", finish="stop")])
    assert [item.choices[0].delta.content for item in received] == ["번호 ", "[전화번호]"]


def test_stream_without_a_finish_chunk_still_delivers_the_rest():
    received = stream([chunk(content="번호 hel"), chunk(content="lo")])
    assert joined(received, "content") == "번호 hello"


def test_logprobs_are_dropped_because_they_repeat_the_tokens():
    item = chunk(content=PHONE)
    item.choices[0].logprobs = {"content": [{"token": PHONE, "logprob": -1.0}]}
    received = stream([item, chunk(finish="stop")])
    assert PHONE not in "".join(item.model_dump_json() for item in received)


def test_held_text_is_not_released_when_the_stream_fails():
    received = stream([chunk(content="번호 010-0000-00")], error=ConnectionError())
    assert joined(received, "content") == "번호 "


def test_held_text_is_not_released_when_the_client_leaves():
    async def upstream():
        yield chunk(content="번호 010-0000-00")
        await asyncio.sleep(60)

    async def leave():
        hook = guardrail().async_post_call_streaming_iterator_hook(None, upstream(), {})
        received = [await anext(hook)]
        waiting = asyncio.ensure_future(anext(hook))
        await asyncio.sleep(0)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        return received + [item async for item in hook]

    assert joined(asyncio.run(leave()), "content") == "번호 "


@pytest.mark.parametrize("signed", [True, False])
@pytest.mark.parametrize("seed", range(50))
def test_thinking_block_shared_by_two_fields_is_masked_once(seed, signed):
    """LiteLLM은 Anthropic의 생각을 두 자리에서 같은 객체로 가리킨다."""
    rng = Random(seed)
    text = f"{random_text(rng)} {TEXT}"
    items = []
    for part, signature in [*((p, "") for p in random_splits(text, rng)), ("", "c2ln")]:
        blocks = [{"type": "thinking", "thinking": part, "index": 0}]
        if signature:
            blocks[0]["signature"] = signature
        both = {"thinking_blocks": blocks, "provider_specific_fields": {"thinking_blocks": blocks}}
        items.append(chunk(reasoning_content=part, content="", **both))
    if not signed:
        items.pop()
    received = stream([*items, chunk(content="답"), chunk(finish="stop")])

    deltas = [item.choices[0].delta for item in received]
    thinking = [d.thinking_blocks[0] for d in deltas if getattr(d, "thinking_blocks", None)]
    assert "".join(block["thinking"] for block in thinking) == mask(text).text
    assert ("signature" in thinking[-1]) is signed, "서명 뒤에 생각이 이어지면 안 된다"
    assert joined(received, "reasoning_content") == mask(text).text


@pytest.mark.parametrize("seed", range(20))
def test_text_completion_stream_equals_batch(seed):
    def part(text, finish=None):
        choice = {"index": 0, "text": text, "finish_reason": finish}
        return TextCompletionResponse(id="cmpl-1", created=1, model="text", choices=[choice])

    parts = [part(p) for p in random_splits(TEXT, Random(seed))]
    received = stream([*parts, part("", "stop")])
    assert "".join(item.choices[0].text for item in received) == mask(TEXT).text
    assert received[-1].choices[0].finish_reason == "stop"


def test_tail_chunk_keeps_the_identity_of_the_stream():
    item = TextCompletionResponse(id="cmpl-1", created=1, model="text", choices=[{"text": WORD}])
    del item.usage  # LiteLLM은 스트림 조각에서 usage를 뺀다
    _, tail = stream([item])
    assert tail.choices[0].text == WORD
    assert tail.model_dump(exclude={"choices"}) == item.model_dump(exclude={"choices"})


# Anthropic /v1/messages 스트림


def sse(event):
    data = json.dumps(event, ensure_ascii=False)
    return f"event: {event['type']}\ndata: {data}\n\n".encode()


def parse(chunks):
    frames = b"".join(chunks).decode().split("\n\n")
    return [json.loads(frame.split("data: ", 1)[1]) for frame in frames if frame]


def message_events(rng):
    blocks = [
        ({"type": "thinking", "thinking": "", "signature": ""}, "thinking_delta", "thinking", TEXT),
        ({"type": "text", "text": ""}, "text_delta", "text", TEXT),
        (
            {"type": "tool_use", "id": "toolu_1", "name": "f", "input": {}},
            *("input_json_delta", "partial_json", ARGUMENTS),
        ),
    ]
    yield {"type": "message_start", "message": {"id": "msg_1", "content": []}}
    for index, (block, kind, field, text) in enumerate(blocks):
        yield {"type": "content_block_start", "index": index, "content_block": block}
        for part in random_splits(text, rng):
            delta = {"type": kind, field: part}
            yield {"type": "content_block_delta", "index": index, "delta": delta}
        if kind == "thinking_delta":
            delta = {"type": "signature_delta", "signature": "c2ln"}
            yield {"type": "content_block_delta", "index": index, "delta": delta}
        yield {"type": "content_block_stop", "index": index}
    yield {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {}}
    yield {"type": "message_stop"}


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
@pytest.mark.parametrize("seed", range(50))
def test_anthropic_stream_equals_batch_however_the_bytes_are_cut(seed, newline):
    rng = Random(seed)
    raw = b"".join(sse(event) for event in message_events(rng)).replace(b"\n", newline)
    cuts = sorted(rng.randint(0, len(raw)) for _ in range(rng.randint(0, 200)))
    pieces = [raw[a:b] for a, b in zip([0, *cuts], [*cuts, len(raw)], strict=True)]

    text = {"thinking": "", "text": "", "partial_json": ""}
    opened, signed = None, False
    for event in parse(stream(pieces)):
        if event["type"] == "content_block_start":
            opened, signed = event["index"], False
        elif event["type"] == "content_block_stop":
            assert opened == event["index"]
            opened = None
        elif event["type"] == "content_block_delta":
            assert opened == event["index"], "닫힌 블록에 글이 오면 안 된다"
            assert not signed, "서명 뒤에 생각이 이어지면 안 된다"
            kind, value = list(event["delta"].items())[1]
            signed = kind == "signature"
            if not signed:
                text[kind] += value
    assert text == {
        "thinking": mask(TEXT).text,
        "text": mask(TEXT).text,
        "partial_json": mask(ARGUMENTS).text,
    }


def test_anthropic_block_that_starts_with_text_joins_its_deltas():
    block = {"type": "text", "text": "번호 010-0000"}
    delta = {"type": "text_delta", "text": "-0000"}
    events = [
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
    ]
    received = parse(stream([sse(event) for event in events]))
    assert received[0]["content_block"]["text"] == "번호 "
    assert received[1]["delta"]["text"] + received[2]["delta"]["text"] == "[전화번호]"


def test_last_anthropic_event_without_a_blank_line_is_delivered():
    received = parse(stream([sse({"type": "message_stop"}).rstrip()]))
    assert received == [{"type": "message_stop"}]


def test_cut_anthropic_event_is_refused():
    with pytest.raises(GuardrailRaisedException):
        stream([sse({"type": "error", "error": {"message": PHONE}})[:-8]])


def test_anthropic_error_event_is_masked_and_ping_passes():
    error = {"type": "error", "error": {"type": "api_error", "message": f"bad {EMAIL}"}}
    received = parse(stream([sse({"type": "ping"}), sse(error)]))
    assert received[0] == {"type": "ping"}
    assert received[1]["error"]["message"] == "bad [이메일]"


def test_held_text_is_dropped_when_anthropic_reports_an_error():
    delta = {"type": "text_delta", "text": WORD}
    error = {"type": "error", "error": {"type": "overloaded_error", "message": "retry"}}
    events = [{"type": "content_block_delta", "index": 0, "delta": delta}, error]
    received = parse(stream([sse(event) for event in events]))
    assert [event["type"] for event in received] == ["content_block_delta", "error"]
    assert received[0]["delta"]["text"] == ""


# Responses 스트림


def event(kind, **fields):
    return OpenAIResponsesAPIConfig.get_event_model_class(kind)(type=kind, **fields)


def response_events(rng):
    at = {"item_id": "item", "output_index": 0}
    texts = [
        ("response.reasoning_summary_text", {"summary_index": 0}, "text", TEXT),
        ("response.output_text", {"content_index": 0}, "text", TEXT),
        ("response.function_call_arguments", {}, "arguments", ARGUMENTS),
        ("response.custom_tool_call_input", {}, "input", TEXT),
    ]
    for stem, place, field, text in texts:
        for part in random_splits(text, rng):
            yield event(f"{stem}.delta", **at, **place, delta=part, logprobs=[{"token": part}])
        yield event(f"{stem}.done", **at, **place, **{field: text})
    content = [{"type": "output_text", "text": TEXT, "annotations": []}]
    message = {"type": "message", "id": "msg_1", "role": "assistant", "content": content}
    message["status"] = "completed"
    response = {"id": "resp_1", "created_at": 1, "output": [message], "status": "completed"}
    yield event("response.completed", response=response)


@pytest.mark.parametrize("seed", range(50))
def test_responses_stream_equals_batch(seed):
    items = list(response_events(Random(seed)))
    for number, item in enumerate(items):
        item.sequence_number = number
    received = stream(items)

    assert [item.sequence_number for item in received] == list(range(len(received)))
    dumped = "".join(item.model_dump_json() for item in received)
    assert PHONE not in dumped
    assert EMAIL not in dumped
    deltas = {}
    for item in received:
        stem, _, phase = item.type.rpartition(".")
        if phase == "delta":
            deltas[stem] = deltas.get(stem, "") + item.delta
        elif phase == "done":
            field = next(f for f in ("text", "arguments", "input") if hasattr(item, f))
            assert deltas.get(stem, "") == getattr(item, field)
    assert received[-1].response.output[0].content[0].text == mask(TEXT).text


@pytest.mark.parametrize("kind", ["response.failed", "error"])
def test_held_text_is_dropped_when_responses_report_an_error(kind):
    at = {"item_id": "item", "output_index": 0, "content_index": 0}
    delta = event("response.output_text.delta", **at, delta=WORD)
    if kind == "error":
        failure = event(kind, code="server_error", message="retry", param=None, sequence_number=1)
    else:
        response = {"id": "resp_1", "created_at": 1, "output": [], "status": "failed"}
        failure = event(kind, response=response)
    received = stream([delta, failure])
    assert [item.type for item in received] == ["response.output_text.delta", kind]


def test_responses_audio_and_image_bytes_are_untouched():
    audio = event("response.audio.delta", delta=PHONE)
    image = {"id": "ig_1", "type": "image_generation_call", "result": PHONE}
    done = event("response.output_item.done", output_index=0, item=image)
    received = stream([audio, done])
    assert received[0].delta == PHONE
    assert received[1].item.result == PHONE


# 모르는 형태


@pytest.mark.parametrize(
    "item",
    [
        {"text": PHONE},
        PHONE,
        f'data: {{"candidates": [{{"content": "{PHONE}"}}]}}\n\n'.encode(),
        f"data: {PHONE}\n\n".encode(),
        sse({"type": "response.output_text.delta", "delta": PHONE}),
    ],
)
def test_unknown_stream_is_refused_instead_of_passed_through(item):
    received = []

    async def upstream():
        yield item

    async def consume():
        hook = guardrail().async_post_call_streaming_iterator_hook(None, upstream(), {})
        async for passed in hook:
            received.append(passed)

    with pytest.raises(GuardrailRaisedException) as error:
        asyncio.run(consume())
    assert received == []
    assert PHONE not in str(error.value)
