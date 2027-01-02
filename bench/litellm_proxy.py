"""실제 LiteLLM proxy 뒤에 가짜 LLM을 두고 garim 가드레일을 돌려 본다. 외부 API는 부르지 않는다.

`uv run --extra litellm python -m bench.litellm_proxy`로 가드레일마다 첫 글이 나오는 시간을 잰다.
"""

import asyncio
import json
import os
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

PHONE = "010-0000-0000"
EMAIL = "user@example.com"
ANSWER = (
    f"안녕하세요. 연락처는 {PHONE}이고 메일은 {EMAIL}입니다. 더 필요한 것이 있으면 말씀해 주세요."
)
ARGUMENTS = json.dumps({"to": EMAIL, "text": PHONE})
CHUNK_SIZE = 3  # 번호와 이메일이 여러 조각으로 나뉜다
INTERVAL = 0.02  # 초당 50조각
START_TIMEOUT = 120
REPEATS = 30

GARIM = {
    "guardrail": "garim.litellm.GarimGuardrail",
    "mode": ["pre_call", "post_call"],
    "default_on": True,
}
MODELS = {  # 부르는 이름: LiteLLM 공급자. 공급자가 다르면 LiteLLM이 응답을 바꾸는 길도 다르다
    "chat": "openai/chat",
    "vllm": "hosted_vllm/chat",
    "broken": "openai/broken",
    "claude": "anthropic/claude",
    "text": "text-completion-openai/text",
}


def _pieces(text: str) -> list[str]:
    return [text[start : start + CHUNK_SIZE] for start in range(0, len(text), CHUNK_SIZE)]


def _sse(event: dict) -> str:
    name = f"event: {event['type']}\n" if "type" in event else ""
    return f"{name}data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _stream(events: Iterator[dict], interval: float = INTERVAL) -> StreamingResponse:
    async def body() -> Any:
        for event in events:
            await asyncio.sleep(interval)
            yield _sse(event)

    return StreamingResponse(body(), media_type="text/event-stream")


def _chat_events(model: str) -> Iterator[dict]:
    def event(finish: str | None = None, **delta: Any) -> dict:
        choice = {"index": 0, "delta": delta, "finish_reason": finish}
        return {"id": "chatcmpl-1", "created": 1, "model": model, "choices": [choice]}

    yield event(role="assistant", content="")
    if model == "broken":
        yield event(content=f"번호 {PHONE[:-2]}")
        raise ConnectionError("가짜 LLM이 답변 도중에 끊긴다")
    yield from (event(reasoning_content=piece) for piece in _pieces(ANSWER))
    yield from (event(content=piece) for piece in _pieces(ANSWER))
    call = {"index": 0, "id": "call_1", "type": "function"}
    yield event(tool_calls=[{**call, "function": {"name": "send", "arguments": ""}}])
    for piece in _pieces(ARGUMENTS):
        yield event(tool_calls=[{"index": 0, "function": {"arguments": piece}}])
    yield event(finish="tool_calls")


def _message_events() -> Iterator[dict]:
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude"}
    usage = {"input_tokens": 1, "output_tokens": 1}
    yield {"type": "message_start", "message": {**message, "content": [], "usage": usage}}
    tool = {"type": "tool_use", "id": "toolu_1", "name": "send", "input": {}}
    blocks = [
        ({"type": "thinking", "thinking": "", "signature": ""}, "thinking", "thinking", ANSWER),
        ({"type": "text", "text": ""}, "text", "text", ANSWER),
        (tool, "input_json", "partial_json", ARGUMENTS),
    ]
    for index, (block, kind, field, text) in enumerate(blocks):
        yield {"type": "content_block_start", "index": index, "content_block": block}
        deltas = [{"type": f"{kind}_delta", field: piece} for piece in _pieces(text)]
        if kind == "thinking":
            deltas.append({"type": "signature_delta", "signature": "c2ln"})
        for delta in deltas:
            yield {"type": "content_block_delta", "index": index, "delta": delta}
        yield {"type": "content_block_stop", "index": index}
    yield {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": usage}
    yield {"type": "message_stop"}


def _response(model: str) -> dict:
    content = [{"type": "output_text", "text": ANSWER, "annotations": []}]
    message = {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed"}
    call = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "send"}
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "model": model,
        "status": "completed",
        "output": [{**message, "content": content}, {**call, "arguments": ARGUMENTS}],
    }


def _response_events(model: str) -> Iterator[dict]:
    response = _response(model)
    texts = [("output_text", "text", ANSWER), ("function_call_arguments", "arguments", ARGUMENTS)]
    for index, (stem, field, text) in enumerate(texts):
        item = response["output"][index]
        at = {"item_id": item["id"], "output_index": index, "content_index": 0}
        yield {"type": "response.output_item.added", "output_index": index, "item": {**item}}
        for piece in _pieces(text):
            yield {"type": f"response.{stem}.delta", **at, "delta": piece}
        yield {"type": f"response.{stem}.done", **at, field: text}
        yield {"type": "response.output_item.done", "output_index": index, "item": item}
    yield {"type": "response.completed", "response": response}


def fake_llm(received: list[dict]) -> FastAPI:
    """받은 요청을 `received`에 쌓고 정해진 답을 한다. Presidio 분석 서버 노릇도 한다."""
    app = FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Any:
        body = await request.json()
        received.append(body)
        if body.get("stream"):
            return _stream(_chat_events(body["model"]))
        function = {"name": "send", "arguments": ARGUMENTS}
        message = {
            "role": "assistant",
            "content": ANSWER,
            "reasoning_content": ANSWER,
            "tool_calls": [{"id": "call_1", "type": "function", "function": function}],
        }
        choice = {"index": 0, "message": message, "finish_reason": "tool_calls"}
        return {"id": "chatcmpl-1", "created": 1, "model": body["model"], "choices": [choice]}

    @app.post("/v1/completions")
    async def completions(request: Request) -> Any:
        body = await request.json()
        received.append(body)
        head = {"id": "cmpl-1", "object": "text_completion", "created": 1, "model": "text"}
        end = {"index": 0, "text": "", "finish_reason": "stop"}
        if body.get("stream"):
            parts = [{"index": 0, "text": piece} for piece in _pieces(ANSWER)]
            return _stream({**head, "choices": [choice]} for choice in [*parts, end])
        return {**head, "choices": [{**end, "text": ANSWER}]}

    @app.post("/v1/messages")
    async def messages(request: Request) -> Any:
        body = await request.json()
        received.append(body)
        if body.get("stream"):
            return _stream(_message_events())
        content = [
            {"type": "thinking", "thinking": ANSWER, "signature": "c2ln"},
            {"type": "text", "text": ANSWER},
            {"type": "tool_use", "id": "toolu_1", "name": "send", "input": json.loads(ARGUMENTS)},
        ]
        usage = {"input_tokens": 1, "output_tokens": 1}
        head = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude"}
        return {**head, "content": content, "stop_reason": "tool_use", "usage": usage}

    @app.post("/v1/responses")
    async def responses(request: Request) -> Any:
        body = await request.json()
        received.append(body)
        if body.get("stream"):
            return _stream(_response_events(body["model"]))
        return _response(body["model"])

    @app.post("/analyze")
    async def analyze() -> list:
        return []

    @app.post("/anonymize")
    async def anonymize(request: Request) -> dict:
        return {"text": (await request.json())["text"], "items": []}

    return app


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def running_proxy(guardrail: dict | None) -> Iterator[tuple[httpx.Client, list[dict]]]:
    """가짜 LLM과 LiteLLM proxy를 띄우고, proxy를 부를 클라이언트와 LLM이 받은 요청을 준다."""
    received: list[dict] = []
    llm_port, proxy_port = _free_port(), _free_port()
    llm_url = f"http://127.0.0.1:{llm_port}"
    llm = uvicorn.Server(
        uvicorn.Config(fake_llm(received), port=llm_port, log_level="critical", lifespan="off")
    )
    thread = threading.Thread(target=llm.run, daemon=True)
    thread.start()

    models = []
    for name, model in MODELS.items():
        base = llm_url if model.startswith("anthropic/") else f"{llm_url}/v1"
        params = {"model": model, "api_base": base, "api_key": "fake"}
        models.append({"model_name": name, "litellm_params": params})
    config: dict[str, Any] = {
        "model_list": models,
        "general_settings": {"fail_startup_on_invalid_guardrail": True},
    }
    if guardrail is not None:
        params = dict(guardrail)
        if params["guardrail"] == "presidio":
            params |= {f"presidio_{role}_api_base": llm_url for role in ("analyzer", "anonymizer")}
        config["guardrails"] = [{"guardrail_name": "under-test", "litellm_params": params}]

    key = f"sk-{secrets.token_hex(16)}"
    environment = {
        **os.environ,
        "LITELLM_MASTER_KEY": key,
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",  # 시작할 때 가격표를 내려받지 않는다
        "LITELLM_TELEMETRY": "False",
    }
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "config.yaml"
        path.write_text(json.dumps(config))  # JSON은 YAML이기도 하다
        log = Path(folder) / "proxy.log"
        with log.open("w") as output:
            proxy = subprocess.Popen(
                [
                    str(Path(sys.executable).with_name("litellm")),
                    *("--config", str(path), "--host", "127.0.0.1", "--port", str(proxy_port)),
                ],
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
        try:
            headers = {"Authorization": f"Bearer {key}"}
            url = f"http://127.0.0.1:{proxy_port}"
            with httpx.Client(base_url=url, headers=headers, timeout=60) as client:
                _wait_until_ready(client, proxy, log)
                yield client, received
        finally:
            proxy.terminate()
            proxy.wait()
            llm.should_exit = True
            thread.join()


def _wait_until_ready(client: httpx.Client, proxy: subprocess.Popen, log: Path) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline and proxy.poll() is None:
        try:
            client.get("/health/liveliness").raise_for_status()
            return
        except httpx.TransportError:
            time.sleep(0.2)
    raise RuntimeError(f"LiteLLM proxy did not start:\n{log.read_text()[-3000:]}")


def chat_times(client: httpx.Client) -> tuple[float, float]:
    """첫 글(생각이나 답변)과 마지막 글이 온 시간(초)."""
    body = {"model": "chat", "stream": True, "messages": [{"role": "user", "content": ANSWER}]}
    started, times = time.perf_counter(), []
    with client.stream("POST", "/v1/chat/completions", json=body) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data: {"):
                choices = json.loads(line.removeprefix("data: "))["choices"]
                deltas = [choice["delta"] for choice in choices]
                if any(d.get("content") or d.get("reasoning_content") for d in deltas):
                    times.append(time.perf_counter() - started)
    return times[0], times[-1]


def main() -> None:
    presidio = {
        "guardrail": "presidio",
        "mode": "post_call",
        "default_on": True,
        "presidio_filter_scope": "output",
    }
    print("가드레일 | 첫 글 p50 | 첫 글 최대 | 마지막 글 p50")
    for name, guardrail in {"없음": None, "garim": GARIM, "Presidio": presidio}.items():
        with running_proxy(guardrail) as (client, _):
            chat_times(client)  # 첫 요청에는 준비 시간이 섞인다
            first, last = zip(*(chat_times(client) for _ in range(REPEATS)), strict=True)
        cells = (statistics.median(first), max(first), statistics.median(last))
        print(" | ".join([name, *(f"{seconds * 1000:,.0f}ms" for seconds in cells)]), flush=True)


if __name__ == "__main__":
    main()
