"""비밀값 모양의 문자열을 실행 중에 만든다. 저장소에는 완성된 모양을 두지 않는다."""

import string
from random import Random

ALNUM = string.ascii_letters + string.digits
URL_SAFE = ALNUM + "_-"
BASE32 = string.ascii_uppercase + "234567"

# 이름: (접두, 이어지는 글자, 확정에 필요한 글자 수, 규칙 이름)
SHAPES = {
    **{
        f"aws_{head.lower()}": (head, BASE32, 16, "aws")
        for head in ("AKIA", "ASIA", "ABIA", "ACCA")
    },
    **{f"github_{kind}": (f"gh{kind}_", ALNUM, 36, "github") for kind in "pousr"},
    "github_pat": ("github_pat_", ALNUM + "_", 30, "github"),
    "openai": ("sk-", ALNUM, 20, "openai"),
    "openai_project": ("sk-proj-", URL_SAFE, 20, "openai"),
    "openai_service": ("sk-svcacct-", URL_SAFE, 20, "openai"),
    "openai_admin": ("sk-admin-", URL_SAFE, 20, "openai"),
    "anthropic": ("sk-ant-", URL_SAFE, 20, "anthropic"),
    "google": ("AIza", URL_SAFE, 35, "google"),
    **{f"slack_{kind}": (f"xox{kind}-", ALNUM + "-", 10, "slack") for kind in "abeoprs"},
    "slack_app": ("xapp-1-", ALNUM + "-", 10, "slack"),
    "jwt": ("eyJ", URL_SAFE, 20, "jwt"),
}
NAMES = tuple(SHAPES)


def secret(name: str, rng: Random, length: int | None = None) -> str:
    """`length`는 접두 뒤 글자 수다. 주지 않으면 확정에 필요한 만큼만 붙인다."""
    head, alphabet, minimum, _ = SHAPES[name]
    return head + "".join(rng.choices(alphabet, k=minimum if length is None else length))


def jwt(rng: Random) -> str:
    """점으로 나뉜 세 부분을 갖춘 JWT 모양."""
    payload, signature = ("".join(rng.choices(URL_SAFE, k=size)) for size in (150, 43))
    return f"{secret('jwt', rng, 33)}.{payload}.{signature}"
