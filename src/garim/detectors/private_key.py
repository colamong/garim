"""PEM 개인 키. 여는 줄부터 닫는 줄까지를 저장하지 않고 버린다.

닫는 줄 없이 끝나는 자리는 셋이다. 키의 줄 모양이 아닌 줄, `=` 채움 뒤에 온 닫는 줄이 아닌
글자, 텍스트의 끝. 줄 모양은 창 안에서만 보고 정한다. 영문 한 낱말만 있는 줄은 본문의 짧은
줄과 구별할 수 없어 본문으로 본다. 본문이 남는 것보다 뒤의 글이 사라지는 쪽을 고른다.
"""

import re
import string

from garim.chars import ESCAPED_PLUS, FILLER, UNICODE_ESCAPE_START
from garim.detectors.base import NO, WAIT, WINDOW, Shape, Undecided, Window, full, prefix

BODY_CHARACTERS = frozenset(string.ascii_letters + string.digits + "+/" + FILLER)

_KEY_TYPES = ("RSA ", "EC ", "DSA ", "OPENSSH ", "ENCRYPTED ")


def marker(word: str) -> Shape:
    """여는 줄(`BEGIN`)이나 닫는 줄(`END`)."""
    return [*f"-----{word} ", [*([*name] for name in _KEY_TYPES), []], *"PRIVATE KEY-----"]


_END = re.compile(full(marker("END")))
_END_PREFIX = re.compile(prefix(marker("END")))

# JSON에서는 `/`를 `\/`로, `+`와 `=`를 `\u002B`와 `\u003d`로 적기도 한다.
_LETTER = rf"(?:[0-9A-Za-z+/]|{FILLER}/|{UNICODE_ESCAPE_START}[/{ESCAPED_PLUS}])"
_PADDING = rf"(?:=|{UNICODE_ESCAPE_START}=)"
# JSON을 다시 JSON 문자열에 담으면 줄바꿈이 `\\n`, `\\\\n`, `\\\\\\\\n`이 된다.
_NESTED_BREAK = rf"(?:{FILLER}\\){{1,4}}[nr]"
_UNFINISHED_ESCAPE = rf"(?:(?:{FILLER}\\){{1,4}}{FILLER}?|{FILLER}{{1,5}})"
_FIRST_LETTER = re.compile(_LETTER)
_LETTERS = re.compile(rf"(?:[0-9A-Za-z+/]++|{_LETTER})*+")
_LETTERS_SO_FAR = re.compile(f"{_LETTER}*+(?:{_UNFINISHED_ESCAPE})?")
_PADDINGS = re.compile(f"{_PADDING}*+")

# 이만큼 이어진 글자는 뒤에 무엇이 와도 본문으로 본다. 더 짧으면 줄이 거기서 끝나야 한다.
_LONG = rf"{_LETTER}{{16}}"
_SPACES = rf"(?: |{FILLER}?\t)*+"
_LINE = re.compile(
    rf"{_LETTER}++{_PADDING}*+{_SPACES}(?:{FILLER}?[\r\n\"'`]|{_NESTED_BREAK}|-----END)"
)
_LINE_SO_FAR = re.compile(
    rf"{_LETTER}*+{_PADDING}*+{_SPACES}(?:{_UNFINISHED_ESCAPE}|-----(?:EN?)?|-{{1,4}})?"
)
_LONG_LINE = re.compile(_LONG)

# `Proc-Type: 4,ENCRYPTED`. 본문보다 앞에만 온다.
_HEADER = re.compile("([0-9A-Za-z-]{1,40}):")
_HEADER_SO_FAR = re.compile("[0-9A-Za-z-]{1,40}")
# 여는 줄과 같은 줄에서는 이 이름만 머리말로 본다. `표식 marker: 설명`이 지워지지 않게 한다.
_ONE_LINE_HEADERS = frozenset({"proc-type", "dek-info", "content-domain", "comment", "version"})
_HEADER_VALUE = re.compile(rf'(?:[^\r\n"{FILLER}-]|{FILLER}[^\r\n]|-(?!----|-{{0,3}}\Z))*+')
_HEADER_VALUE_STOPS = re.compile(f"{FILLER}|-{{0,4}}")

# 빈칸은 이만큼씩 버린다. 더 붙잡으면 닫는 줄까지 64자를 넘는다.
_MAX_BLANKS = 12
_BLANK = rf"(?:{FILLER}?[\r\n\t]| )"
_BLANKS = re.compile(f"(?:{_NESTED_BREAK}){{1,2}}+|{_BLANK}{{0,{_MAX_BLANKS}}}+")
_FULL_BLANKS = re.compile(f"{_BLANK}{{{_MAX_BLANKS}}}")

# 로그처럼 줄마다 다른 글이 낀 본문은 긴 줄만 이어서 본다. 머리말 두 줄을 넘길 수 있는 거리다.
_MAX_GAP = 256
# 소스 코드의 `" +` 줄바꿈 `"`, 목록의 `", "`, 인용문의 `> `처럼 기호만 끼면 짧은 줄도 본다.
_MAX_GLUE = 24
_GLUE_CHARACTERS = r"[\0 \t\r\n\"'`,.;+*/|>#\\-]"
_LINE_BREAK = re.compile(rf"[\r\n]|{_NESTED_BREAK}")
_SEPARATOR = rf"[\r\n]|{_NESTED_BREAK}|[\"'`]{_SPACES}[,+]{_SPACES}{FILLER}?[\"'`]"
_GLUE = re.compile(rf"(?=.*(?:{_SEPARATOR}))(?:{_NESTED_BREAK}|{_GLUE_CHARACTERS})*", re.DOTALL)
_PROPERTY_NAME = re.compile(rf"{_LETTER}++[\"'](?P<colon>:|\Z)")
_QUOTES = ('"', "'", "`")
_NUMBER = re.compile("[0-9eE+]{16}")


class PrivateKeyTail:
    """머리말, 본문, 닫는 줄을 차례로 건너뛴다. 글자는 남기지 않는다."""

    def __init__(self, *, continued: bool = False) -> None:
        self.has_body = continued
        self.has_one_line_header = False  # 값에 본문이 섞였을 수 있다
        self.is_complete = False  # 닫는 줄이나 `=` 채움을 봐서 본문이 더 없다
        self._in_header = False
        self._in_letters = continued
        self._is_opening_line = True

    def skip(self, text: str, pos: int, final: bool) -> tuple[int, bool]:
        while True:
            if self._in_header:
                pos = _HEADER_VALUE.match(text, pos).end()
                if not final and _HEADER_VALUE_STOPS.fullmatch(text, pos):
                    return pos, False
                self._in_header = False
            if self._in_letters:
                pos = _LETTERS.match(text, pos).end()
                if not final and _LETTERS_SO_FAR.fullmatch(text, pos):
                    return pos, False
                self._in_letters = False
                self.is_complete = _PADDINGS.match(text, pos).end() > pos
            if self.is_complete:
                pos = _PADDINGS.match(text, pos).end()

            seen = text[pos : pos + WINDOW]
            known = final or len(seen) == WINDOW
            blanks = _BLANKS.match(seen).end()
            if _LINE_BREAK.search(seen, 0, blanks):
                self._is_opening_line = False
            if _FULL_BLANKS.match(seen):
                pos += blanks
                continue
            after = seen[blanks:]
            if closing := _END.match(after):
                self.is_complete = True
                return pos + blanks + closing.end(), True
            if not known and (
                _END_PREFIX.fullmatch(after) or re.fullmatch(_UNFINISHED_ESCAPE, after)
            ):
                return pos, False
            if self.is_complete:
                return pos, True
            if not self.has_body and not _LONG_LINE.match(after):
                header = _HEADER.match(after)
                if header and (not self._is_opening_line or header[1].lower() in _ONE_LINE_HEADERS):
                    pos += blanks + header.end()
                    self._in_header = True
                    self.has_one_line_header |= self._is_opening_line
                    continue
                if not known and _HEADER_SO_FAR.fullmatch(after):
                    return pos, False
            is_line = _is_line(after, known)
            if is_line is WAIT:
                return pos, False
            if is_line is NO:
                return pos, True
            pos += blanks
            self._in_letters = self.has_body = True


def _is_line(text: str, known: bool) -> bool | Undecided:
    """`text`가 본문의 줄로 시작하는가. `known`이면 기다리지 않는다."""
    if _LONG_LINE.match(text) or _LINE.match(text):
        return True
    if not _LINE_SO_FAR.fullmatch(text):
        return NO
    if not known:
        return WAIT
    return True if _FIRST_LETTER.match(text) else NO


def match_continued(w: Window, *, has_body: bool) -> int | Undecided:
    """바로 앞에서 끊긴 본문이 이어지면 첫 글자의 길이를 돌려준다."""
    is_inside_escape = w.left.endswith(FILLER) and w.text[0] in (FILLER, "/")
    if w.prev_gap > _MAX_GAP or is_inside_escape:
        return NO
    is_full = len(w.text) == WINDOW
    known = w.at_end or is_full
    is_all_letters = _LETTERS_SO_FAR.fullmatch(w.text) is not None
    first = _FIRST_LETTER.match(w.text)
    # JSON에서 따옴표 밖의 숫자, `true`, `null`은 가리면 안 된다.
    is_quoted = w.left.endswith(_QUOTES)
    if _LONG_LINE.match(w.text) or (is_full and is_all_letters):
        return first.end() if is_quoted or not _NUMBER.match(w.text) else NO
    if not known and is_all_letters:
        return WAIT
    glue = w.left[len(w.left) - w.prev_gap :] if w.prev_gap <= _MAX_GLUE else ""
    if not _GLUE.fullmatch(glue) or ('"' in glue and not is_quoted):
        return NO
    # `text.split("여는 줄", "utf8")`의 뒤 문자열은 본문이 아니다.
    if not has_body and not _LINE_BREAK.search(glue):
        return NO
    if name := _PROPERTY_NAME.match(w.text):
        if name["colon"]:
            return NO
        if not known:
            return WAIT
    is_line = _is_line(w.text, known)
    return first.end() if is_line is True else is_line
