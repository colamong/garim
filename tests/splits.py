"""조각 나누기 도우미."""

from collections.abc import Iterator
from random import Random


def random_splits(text: str, rng: Random) -> list[str]:
    """이어 붙이면 `text`가 되는 무작위 조각. 빈 조각도 섞인다."""
    count = rng.randint(0, rng.choice([1, 3, 10, len(text) + 1]))
    cuts = sorted(rng.randint(0, len(text)) for _ in range(count))
    return [text[start:end] for start, end in zip([0, *cuts], [*cuts, len(text)], strict=True)]


def two_splits(text: str) -> Iterator[list[str]]:
    for cut in range(len(text) + 1):
        yield [text[:cut], text[cut:]]
