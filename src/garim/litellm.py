"""LiteLLM proxy 가드레일. `pip install 'garim[litellm]'`로 설치했을 때만 불러올 수 있다."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any, ClassVar

from litellm.exceptions import GuardrailRaisedException
from litellm.integrations.custom_guardrail import CustomGuardrail
from litellm.types.guardrails import GuardrailEventHooks
from litellm.types.utils import ModelResponseStream, TextCompletionResponse
from pydantic import BaseModel

from garim.model import Policy
from garim.scanner import StreamMasker, mask

# 문자열이 놓인 자리. 목록의 원소는 `index`가 있으면 그 번호, 없으면 순서로 적는다.
Path = tuple[str | int, ...]
Replace = Callable[[Path, str], str]

# 요청에서 사람이 쓴 글이 들어가는 칸. 나머지는 설정이라 건드리지 않는다.
_BODY = (
    *("messages", "system", "prompt", "suffix", "prediction", "input", "instructions"),
    *("query", "documents", "contents", "systemInstruction", "system_instruction"),
)
# 바꾸면 깨지는 식별자, 서명, 파일 바이트, 벡터.
_OPAQUE = frozenset(
    {
        *("id", "name", "model", "signature", "thought_signature"),
        *("b64_json", "partial_image_b64", "file_data", "embedding"),
    }
)
# chat 조각에서 다음 조각으로 이어지는 글의 첫 이름과 끝 이름. 나머지 문자열은 조각마다 온전하다.
_CONTINUED = frozenset(
    {
        *("text", "content", "refusal", "reasoning_content", "reasoning", "tool_calls"),
        *("function_call", "thinking_blocks", "reasoning_details", "reasoningContent", "audio"),
    }
)
_TEXTS = frozenset(
    {
        *("text", "content", "refusal", "reasoning_content", "reasoning", "summary"),
        *("arguments", "input", "thinking", "transcript"),
    }
)
# 답변이 시작되면 끝난 것으로 보는 칸.
_THOUGHTS = (
    *("reasoning_content", "reasoning", "thinking_blocks", "reasoning_details"),
    "provider_specific_fields",
)
_ANTHROPIC_DELTAS = {
    "text": "text_delta",
    "thinking": "thinking_delta",
    "partial_json": "input_json_delta",
}
_ANTHROPIC_EVENTS = frozenset(
    {
        *("message_start", "message_delta", "message_stop", "ping", "error"),
        *("content_block_start", "content_block_delta", "content_block_stop"),
    }
)
# LiteLLM이 다른 API의 생각을 Responses로 바꾸며 encrypted_content에 넣은 JSON 평문.
_PLAIN_JSON = re.compile(r"(litellm_enc:[^;]*;)?(?=[\[{])")
_RESPONSE_ENDS = ("response.completed", "response.incomplete")
_RESPONSE_ERRORS = ("response.failed", "error")
# 도구에 넘기는 JSON이 놓인 칸. `_OBJECT`는 이미 객체로 풀린 것을 가리키는 이름이다.
_OBJECT = "{}"
_ARGUMENTS = ("arguments", "partial_json", _OBJECT)
_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|(.))", re.DOTALL)
_CUT_ESCAPE = re.compile(r"(?<!\\)(?:\\\\)*(\\(?:u[0-9a-fA-F]{0,3})?)\Z")
_QUOTE_OR_LABEL = re.compile(r'\\.?|"|-?\[[^\[\]",]*[가-힣][^\[\]",]*\]', re.DOTALL)


class GarimGuardrail(CustomGuardrail):
    """요청과 응답의 글을 가린다. 스트리밍 응답은 모으지 않고 조각마다 가린다.

    가릴 항목을 바꾸려면 하위 클래스에서 `policy`를 바꾸고 설정이 그 클래스를 가리키게 한다.
    """

    policy: ClassVar[Policy] = Policy()
    # 이 값이 거짓이면 LiteLLM은 아래 훅 대신 apply_guardrail만 부르고, 스트림에서 바꾼 글을 버린다.
    use_native_lifecycle_hooks: ClassVar[bool] = True

    def __init__(self, **params: Any) -> None:
        # LiteLLM은 ValueError면 이 가드레일만 빼고 뜬다. 다른 예외로 proxy를 멈춘다.
        for flag in ("run_in_parallel", "scan_raw_request"):
            if params.get(flag):
                raise RuntimeError(f"garim cannot use {flag}: LiteLLM discards the masked text")
        modes = [GuardrailEventHooks.pre_call, GuardrailEventHooks.post_call]
        try:
            super().__init__(supported_event_hooks=modes, **params)
        except ValueError as error:
            raise RuntimeError(f"garim cannot start: {error}") from error
        if not any(self._event_hook_is_event_type(mode) for mode in modes):
            raise RuntimeError("garim cannot start: mode is empty")

    async def async_pre_call_hook(
        self, user_api_key_dict: Any, cache: Any, data: dict, call_type: str
    ) -> dict:
        body = {key: data[key] for key in _BODY if key in data}
        if any(_has_tokens(body.get(key)) for key in ("prompt", "input")):
            message = "garim cannot mask token ids, send text instead"
            raise GuardrailRaisedException(self.guardrail_name, message)
        # 긴 대화는 수백 ms까지 걸린다. 그동안 다른 요청이 멈추지 않게 한다.
        await asyncio.to_thread(_rewrite, body, _whole(self.policy))
        data.update(body)
        return data

    async def async_post_call_success_hook(
        self, data: dict, user_api_key_dict: Any, response: Any
    ) -> Any:
        await asyncio.to_thread(_rewrite, response, _whole(self.policy))
        return response

    async def async_post_call_streaming_iterator_hook(
        self, user_api_key_dict: Any, response: AsyncIterator[Any], request_data: dict
    ) -> AsyncIterator[Any]:
        """끝까지 온 스트림만 붙잡은 글을 내보낸다. 오류나 취소로 끊기면 버린다."""
        stream = _Stream(self.policy, self.guardrail_name)
        async for item in response:
            for masked in stream.push(item):
                yield masked
        for masked in stream.end():
            yield masked

    async def apply_guardrail(
        self, inputs: dict, request_data: dict, input_type: str, logging_obj: Any = None
    ) -> dict:
        """관리 화면의 가드레일 시험이 부른다. 요청과 응답은 위의 훅이 가린다."""
        return {**inputs, "texts": [mask(t, self.policy).text for t in inputs.get("texts", [])]}


class _ArgumentsMasker:
    """도구에 넘기는 JSON 문자열을 JSON으로 읽히게 가린다. 쓰는 법은 `StreamMasker`와 같다.

    `\\u0040`처럼 적은 글자는 풀어서 본다. 따옴표 없는 숫자를 가린 자리에는 따옴표를 붙인다.
    `{`로 시작하지 않는 글은 JSON이 아니라서 따옴표를 붙이지 않는다.
    """

    def __init__(self, policy: Policy) -> None:
        self._masker = StreamMasker(policy)
        self._cut = ""  # 조각 끝에서 잘린 이스케이프
        self._started = self._object = False  # 글이 왔는지, `{`로 시작했는지.
        self._minus = ""  # 문자열 밖의 음수 부호. 뒤의 숫자가 가려지면 함께 뺀다.
        self._quoted = self._escaped = False  # 내보낸 글의 끝이 문자열 안인지, `\\` 바로 뒤인지

    def feed(self, text: str) -> str:
        text = self._cut + text
        self._object = self._object or (not self._started and text.lstrip()[:1] == "{")
        self._started = self._started or bool(text.strip())
        cut = _CUT_ESCAPE.search(text)
        end = cut.start(1) if cut else len(text)
        self._cut = text[end:]
        return self._quote(self._masker.feed(_ESCAPE.sub(_unescape, text[:end])).text)

    def finish(self) -> str:
        rest = self._masker.feed(self._cut).text + self._masker.finish().text
        return self._quote(rest) + self._minus

    def _quote(self, text: str) -> str:
        text = self._minus + text
        skipped = text[:1] if self._escaped else ""
        self._escaped = self._escaped and not text

        def replace(found: re.Match[str]) -> str:
            token = found[0]
            if token == '"':
                self._quoted = not self._quoted
            elif token == "\\":
                self._escaped = True
            elif token[-1] == "]" and self._object and not self._quoted:
                return f'"{token.removeprefix("-")}"'
            return token

        quoted = skipped + _QUOTE_OR_LABEL.sub(replace, text[len(skipped) :])
        self._minus = "-" if quoted.endswith("-") and not self._quoted else ""
        return quoted.removesuffix(self._minus)


class _TextMasker:
    """`StreamMasker`에서 글만 받는다."""

    def __init__(self, policy: Policy) -> None:
        self._masker = StreamMasker(policy)

    def feed(self, text: str) -> str:
        return self._masker.feed(text).text

    def finish(self) -> str:
        return self._masker.finish().text


def _masker(path: Path, policy: Policy) -> _ArgumentsMasker | _TextMasker:
    return (_ArgumentsMasker if path[-1] in _ARGUMENTS else _TextMasker)(policy)


def _whole(policy: Policy) -> Replace:
    """한 번에 온 글을 가리는 함수."""

    def replace(path: Path, text: str) -> str:
        masker = _masker(path, policy)
        return masker.feed(text) + masker.finish()

    return replace


def _unescape(found: re.Match[str]) -> str:
    """같은 글자를 한 가지로 적는다. 검출기는 줄바꿈을 `\\n`으로 안다."""
    if found[2]:
        return "/" if found[2] == "/" else found[0]
    char = chr(int(found[1], 16))
    if "\ud800" <= char <= "\udfff":  # 이모지의 반쪽
        return found[0]
    return json.dumps(char, ensure_ascii=False)[1:-1]


def _has_tokens(value: Any) -> bool:
    """글 대신 토큰 번호가 든 목록인지."""
    if not isinstance(value, list):
        return False
    return any(isinstance(item, int) or _has_tokens(item) for item in value)


class _Stream:
    """응답 스트림 하나. 글이 이어지는 자리마다 `StreamMasker`를 따로 둔다."""

    def __init__(self, policy: Policy, guardrail_name: str | None) -> None:
        self._policy = policy
        self._guardrail_name = guardrail_name
        # 자리마다 가리는 중인 글과, 붙잡은 글을 담아 보낼 조각을 만드는 함수.
        self._open: dict[Path, tuple[_ArgumentsMasker | _TextMasker, Callable[[str], Any]]] = {}
        self._mask = _whole(policy)
        self._bytes = b""  # 아직 다 오지 않은 SSE 이벤트
        self._added = 0  # 끼워 넣은 Responses 이벤트 수

    def push(self, item: Any) -> Iterator[Any]:
        if isinstance(item, ModelResponseStream | TextCompletionResponse):
            return self._chat(item)
        if isinstance(item, bytes):
            return self._anthropic(item)
        if isinstance(item, BaseModel) and isinstance(getattr(item, "type", None), str):
            return self._responses(item)
        raise self._refusal(f"stream of {type(item).__name__}")

    def end(self) -> Iterator[Any]:
        if self._bytes.strip():  # 마지막 이벤트 뒤에 빈 줄을 빼먹은 응답
            yield from self._anthropic(b"\n\n")
        yield from self.finish()

    def finish(self, prefix: Path = ()) -> Iterator[Any]:
        """`prefix`로 시작하는 자리를 닫고 남은 글을 조각으로 내보낸다."""
        for path in [path for path in self._open if path[: len(prefix)] == prefix]:
            masker, tail = self._open.pop(path)
            if rest := masker.finish():
                yield tail(rest)

    def _feed(self, path: Path, text: str, tail: Callable[[str], Any]) -> str:
        masker = self._open[path][0] if path in self._open else _masker(path, self._policy)
        self._open[path] = masker, tail
        return masker.feed(text)

    def _refusal(self, shape: str) -> GuardrailRaisedException:
        """모르는 형태는 가렸다고 볼 수 없어 보내지 않는다. 메시지에 원문을 적지 않는다."""
        return GuardrailRaisedException(self._guardrail_name, f"garim cannot mask this {shape}")

    def _chat(self, item: ModelResponseStream | TextCompletionResponse) -> Iterator[Any]:
        ended = [prefix for choice in item.choices for prefix in _ended(choice)]

        def tail(path: Path, rest: str) -> Any:
            return item.model_copy(
                update={"choices": type(item)(choices=_nested(path[1:], rest)).choices}
            )

        def replace(path: Path, text: str) -> str:
            if not _continues(path):
                return self._mask(path, text)
            masked = self._feed(path, text, lambda rest: tail(path, rest))
            if any(path[: len(prefix)] == prefix for prefix in ended):
                masked += self._open.pop(path)[0].finish()
            return masked

        _rewrite(item, replace)
        for prefix in ended:
            yield from self.finish(prefix)
        yield item

    def _anthropic(self, chunk: bytes) -> Iterator[bytes]:
        *frames, self._bytes = (self._bytes + chunk).replace(b"\r\n", b"\n").split(b"\n\n")
        for frame in frames:
            lines = frame.decode().split("\n")
            data = "\n".join(line[5:] for line in lines if line.startswith("data:"))
            if not data:
                continue
            try:
                event = json.loads(data)
            except ValueError:
                raise self._refusal("server-sent event") from None
            if not isinstance(event, dict) or event.get("type") not in _ANTHROPIC_EVENTS:
                raise self._refusal("server-sent event")
            yield from self._anthropic_event(event)

    def _anthropic_event(self, event: dict) -> Iterator[bytes]:
        index = event.get("index")

        def tail(field: str, rest: str) -> bytes:
            delta = {"type": _ANTHROPIC_DELTAS[field], field: rest}
            return _sse({"type": "content_block_delta", "index": index, "delta": delta})

        def replace(path: Path, text: str) -> str:
            parent, field = path[0], path[-1]
            direct = len(path) == 2 and parent in ("delta", "content_block")
            if direct and field in _ANTHROPIC_DELTAS:
                return self._feed((index, field), text, lambda rest: tail(field, rest))
            return self._mask(path, text)

        signed = event.get("delta", {}).get("type") == "signature_delta"
        if signed or event["type"] == "content_block_stop":
            yield from self.finish((index,))
        elif event["type"] == "error":
            self._open.clear()
        _rewrite(event, replace)
        yield _sse(event)

    def _responses(self, event: BaseModel) -> Iterator[BaseModel]:
        stem, _, phase = event.type.rpartition(".")
        place = [getattr(event, f"{at}_index", None) for at in ("output", "content", "summary")]
        slot = (stem, *place)
        at = (*slot, "arguments" if stem.endswith("_arguments") else "text")

        def replace(path: Path, text: str) -> str:
            if phase == "delta" and path == ("delta",):
                return self._feed(at, text, lambda rest: event.model_copy(update={"delta": rest}))
            return self._mask(path, text)

        number = getattr(event, "sequence_number", None)
        _rewrite(event, replace)
        rest = ()
        if phase == "done":
            rest = self.finish(slot)
        elif event.type in _RESPONSE_ENDS:
            rest = self.finish()
        elif event.type in _RESPONSE_ERRORS:
            self._open.clear()
        for added in rest:
            if number is not None:
                added.sequence_number = number + self._added
            self._added += 1
            yield added
        if number is not None:
            event.sequence_number = number + self._added
        yield event


def _rewrite(node: Any, replace: Replace, path: Path = (), seen: set[int] | None = None) -> None:
    """`node` 안의 문자열을 `replace(자리, 글)`의 결과로 제자리에서 바꾼다."""
    seen = set() if seen is None else seen
    if id(node) in seen:  # LiteLLM은 같은 객체를 두 자리에서 가리키기도 한다.
        return
    seen.add(id(node))
    if isinstance(node, list):
        items, kind = list(enumerate(node)), None
    elif isinstance(node, dict):
        items, kind = list(node.items()), node.get("type")
    elif isinstance(node, BaseModel):
        items, kind = list(BaseModel.__iter__(node)), getattr(node, "type", None)
    else:
        return

    for key, value in items:
        if value is None or _is_opaque(key, value, kind):
            continue
        if key == "encrypted_content" and isinstance(value, str):
            head = _PLAIN_JSON.match(value)
            if head is None:
                continue
            plain = json.loads(value[head.end() :])
            _rewrite(plain, replace, (*path, key))
            new = head[0] + json.dumps(plain)
        elif isinstance(value, str):
            new = replace((*path, key), value)
        elif isinstance(key, str) and key.endswith("logprobs"):
            # 원문 토큰이 그대로 들어 있고, 가린 글과는 맞지 않는다.
            new = [] if isinstance(value, list) else None
        elif key in ("input", "args", "arguments") and isinstance(value, dict):
            # JSON으로 펴서 가리면 키가 번호의 이름표가 된다.
            raw = json.dumps(value, ensure_ascii=False)
            new = json.loads(replace((*path, key, _OBJECT), raw))
        else:
            place = _index(value, key) if isinstance(node, list) else key
            _rewrite(value, replace, (*path, place), seen)
            continue
        if new == value:
            continue
        if isinstance(node, BaseModel):
            setattr(node, key, new)
        else:
            node[key] = new


def _is_opaque(key: str | int, value: Any, kind: Any) -> bool:
    """바꾸면 깨지는 값인지. `kind`는 같은 객체의 `type`이다."""
    if not isinstance(key, str):
        return False
    if key in _OPAQUE or key.endswith("_id"):
        return True
    if not isinstance(value, str):
        return False
    return (
        # Anthropic의 글 문서만 글을 data에 담는다.
        (key == "data" and kind != "text")
        or (key == "result" and kind == "image_generation_call")
        or (key == "delta" and kind == "response.audio.delta")
        or (key in ("url", "image_url") and value.startswith("data:"))
    )


def _index(value: Any, position: int) -> int:
    index = value.get("index") if isinstance(value, dict) else getattr(value, "index", None)
    return index if isinstance(index, int) else position


def _continues(path: Path) -> bool:
    """chat 조각에서 다음 조각으로 이어지는 글인지."""
    if path[0] != "choices":
        return False
    names = [name for name in path[2:] if name not in ("delta", "provider_specific_fields")]
    return names[0] in _CONTINUED and names[-1] in _TEXTS


def _ended(choice: Any) -> list[Path]:
    """이 조각에서 끝나는 글의 자리."""
    path = ("choices", choice.index)
    if choice.finish_reason:
        return [path]
    delta = getattr(choice, "delta", None)
    answers = ("content", "refusal", "tool_calls", "function_call")
    answered = any(getattr(delta, name, None) for name in answers)
    signed = any(block.get("signature") for block in getattr(delta, "thinking_blocks", None) or ())
    return [(*path, "delta", name) for name in _THOUGHTS] if answered or signed else []


def _nested(path: Path, text: str) -> Any:
    """`path` 자리에 `text`만 든 구조. `(0, "text")`면 `[{"index": 0, "text": text}]`다."""
    node: Any = text
    for name in reversed(path):
        if isinstance(name, int):
            node = [{"index": name, **node}]
        else:
            node = {"type": name, name: node} if name == "thinking" else {name: node}
    return node


def _sse(event: dict) -> bytes:
    data = json.dumps(event, ensure_ascii=False)
    return f"event: {event['type']}\ndata: {data}\n\n".encode()
