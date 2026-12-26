"""판정에 쓰는 1:1 글자 바꾸기와 경계 판정. 글자 수를 바꾸지 않아 원문 위치가 유지된다."""

_FULLWIDTH_OFFSET = 0xFEE0
_FULLWIDTH_ALNUM = (*range(0xFF10, 0xFF1A), *range(0xFF21, 0xFF3B), *range(0xFF41, 0xFF5B))
# 하이픈·대시 6종(U+2010~U+2015), 빼기 기호, 전각 하이픈
_HYPHENS = (*range(0x2010, 0x2016), 0x2212, 0xFF0D)
# 줄바꿈 없는 공백, 숫자 폭 공백, 좁은 줄바꿈 없는 공백, 전각 공백
_SPACES = (0x00A0, 0x2007, 0x202F, 0x3000)

_TABLE = {
    **{code: code - _FULLWIDTH_OFFSET for code in _FULLWIDTH_ALNUM},
    **dict.fromkeys(_HYPHENS, ord("-")),
    **dict.fromkeys(_SPACES, ord(" ")),
}


def normalize(text: str) -> str:
    """전각 영문·숫자, 하이픈류, 줄바꿈 없는 공백을 ASCII로 바꾼다. 길이는 그대로다."""
    return text if text.isascii() else text.translate(_TABLE)


def is_ascii_alnum(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()
