"""PEM 개인 키. 여는 줄부터 닫는 줄까지를 저장하지 않고 버린다.

닫는 줄이 없으면 본문의 구조로 끝을 정한다. PEM 본문은 줄 길이가 같고 마지막 줄만 짧거나
`=`로 끝난다(RFC 7468). 그 뒤에 닫는 줄이 오지 않으면 거기까지를 값으로 본다. 본문이
남는 것과 뒤의 글이 사라지는 것 중 하나를 골라야 하면 뒤의 글을 버린다.
"""

import re
import string

from garim.chars import FILLER
from garim.detectors.base import NO, WAIT, WINDOW, Shape, Undecided, Window, full, prefix

NAME = "private_key"
BODY_CHARACTERS = frozenset(string.ascii_letters + string.digits + "+/" + FILLER)

_KEY_TYPES = ("RSA ", "EC ", "DSA ", "OPENSSH ", "ENCRYPTED ")


def marker(word: str) -> Shape:
    """여는 줄(`BEGIN`)이나 닫는 줄(`END`)."""
    return [*f"-----{word} ", [*([*name] for name in _KEY_TYPES), []], *"PRIVATE KEY-----"]


_END = re.compile(full(marker("END")))
_END_PREFIX = re.compile(prefix(marker("END")))

# JSON에서 `/`를 `\/`로 적기도 한다.
_LETTER = rf"(?:[0-9A-Za-z+/]|{FILLER}/)"
_LETTERS = re.compile(f"{_LETTER}*+")
_LETTERS_SO_FAR = re.compile(f"{_LETTER}*+{FILLER}?")
_PADDING = re.compile("=*+")
_HEADER_VALUE = re.compile(rf'(?:[^\r\n"{FILLER}]|{FILLER}[^\r\n])*+')

# 빈칸은 이만큼씩 버린다. 더 붙잡으면 닫는 줄까지 64자를 넘는다.
_MAX_BLANKS = 12
_BLANKS = re.compile(rf"(?:{FILLER}?[\r\n\t]| ){{0,{_MAX_BLANKS}}}+")
_FULL_BLANKS = re.compile(rf"(?:{FILLER}?[\r\n\t]| ){{{_MAX_BLANKS}}}")

# 글이 이만큼 띄어쓰기 없이 이어지는 일은 드물어 본문으로 본다.
_LONG_RUN = re.compile(f"{_LETTER}{{32}}")

# 줄마다 붙은 시각처럼 본문 사이에 낀 글자가 이만큼을 넘지 않으면 이어진 본문으로 본다.
_MAX_GAP = 64
# 소스 코드의 `" +` 줄바꿈 `"`이나 인용문의 `> `처럼 기호만 끼면 짧은 마지막 줄까지 본다.
_MAX_GLUE = 24
_GLUE_CHARACTER = r"[\0-/:-@\[-`{-\x7f]"
_GLUE = re.compile(_GLUE_CHARACTER + "+")
_LAST_LINE = re.compile(
    rf"{_LETTER}+(?:={{1,2}}(?![0-9A-Za-z+/=])|{_GLUE_CHARACTER}{{0,20}}?-----END)"
)
_LAST_LINE_SO_FAR = re.compile(rf"{_LETTER}+(?:{FILLER}|{_GLUE_CHARACTER}{{0,25}}E?N?)")


def match_continued(w: Window) -> int | Undecided:
    """바로 앞에서 끊긴 본문이 이어지면 첫 글자의 길이를 돌려준다."""
    if w.prev_gap > _MAX_GAP or not _LETTERS.match(w.text).end():
        return NO
    first = 2 if w.text[0] == FILLER else 1
    if _LONG_RUN.match(w.text):
        return first
    may_grow = not w.at_end and len(w.text) < WINDOW
    if may_grow and _LETTERS_SO_FAR.fullmatch(w.text):
        return WAIT
    if w.prev_gap > _MAX_GLUE or not _GLUE.fullmatch(w.left[len(w.left) - w.prev_gap :]):
        return NO
    if may_grow and _LAST_LINE_SO_FAR.fullmatch(w.text):
        return WAIT
    return first if _LAST_LINE.match(w.text) else NO


class PrivateKeyTail:
    """머리말, 본문, 닫는 줄을 차례로 건너뛴다. 줄 길이만 기억하고 글자는 남기지 않는다."""

    def __init__(self, continued: int = 0) -> None:
        self._in_line = continued > 0
        self._in_header = False
        self._may_be_header = not continued
        self._needs_proof = not continued  # 다음 글자가 본문이라는 근거가 있어야 한다
        self._length = min(continued, 1)  # 지금 줄에서 지나온 글자 수
        self._width = 0  # 지금까지 가장 긴 줄
        self._is_opening = not continued  # 여는 줄에서 아직 줄이 바뀌지 않았다
        self._after_padding = False

    def skip(self, text: str, pos: int, final: bool) -> tuple[int, bool]:
        while True:
            if self._in_header:
                pos = _HEADER_VALUE.match(text, pos).end()
                if len(text) - pos < 2 and not final and text[pos:] in ("", FILLER):
                    return pos, False
                self._in_header = False
            elif self._in_line:
                pos, waiting = self._skip_line(text, pos, final)
                if waiting:
                    return pos, final
                if self._in_line or self._in_header:
                    continue
            pos, ended = self._skip_blanks(text, pos, final)
            if ended is None:
                return pos, final
            if ended:
                return pos, True

    def _skip_line(self, text: str, pos: int, final: bool) -> tuple[int, bool]:
        """줄의 남은 글자를 건너뛴 위치와, 더 기다려야 하는지를 돌려준다."""
        end = _LETTERS.match(text, pos).end()
        self._length += end - pos - text.count(FILLER, pos, end)
        after = text[end : end + 2]
        if not after or (len(after) == 1 and after in (FILLER, "-") and not final):
            return end, True
        if self._may_be_header and after[0] == ":":
            self._in_line, self._in_header, self._length = False, True, 0
        elif self._may_be_header and after[0] == "-" and after[1:].isalnum():
            return end + 1, False  # `Proc-Type`의 하이픈
        elif after[0] == "=":
            end = _PADDING.match(text, end).end()
            self._end_line(is_last=True)
            self._after_padding = True
        else:
            self._in_line = False
        return end, False

    def _end_line(self, is_last: bool) -> None:
        self._in_line = self._may_be_header = False
        self._needs_proof = is_last or self._length < self._width
        self._width = 0 if self._needs_proof else self._length
        self._length = 0

    def _skip_blanks(self, text: str, pos: int, final: bool) -> tuple[int, bool | None]:
        """빈칸 뒤에 키가 이어지면 그 앞까지 건너뛴다. 끝났는지 모르면 `None`이다."""
        while True:
            seen = text[pos : pos + WINDOW]
            known = final or len(seen) == WINDOW
            if self._after_padding:
                pos, seen = pos + len(seen) - len(seen.lstrip("=")), seen.lstrip("=")
            blanks = _BLANKS.match(seen).end()
            if "\n" in seen[:blanks] or "\r" in seen[:blanks]:
                self._start_line()
            if _FULL_BLANKS.match(seen):
                pos += blanks
                self._after_padding = False
                continue
            after = seen[blanks:]
            if closing := _END.match(after):
                return pos + blanks + closing.end(), True
            if not known and (after == FILLER or _END_PREFIX.fullmatch(after)):
                return pos, None
            if self._needs_proof:
                if not _LONG_RUN.match(after):
                    undecided = not known and _LETTERS_SO_FAR.fullmatch(after)
                    return pos, None if undecided else True
                self._needs_proof = False
            elif not _LETTERS.match(after).end():
                return pos, True
            self._in_line, self._after_padding = True, False
            return pos + blanks, False

    def _start_line(self) -> None:
        """줄이 바뀌었다. 같은 줄바꿈을 두 번 봐도 결과가 같다."""
        if self._is_opening:
            self._is_opening = self._needs_proof = False
        if self._length:
            self._end_line(is_last=False)
