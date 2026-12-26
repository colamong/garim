# 기여 안내

- **이슈를 먼저 열어 주세요.** 무엇을 왜 바꿀지 합의한 뒤 PR을 보내 주세요. 합의 없이 온 PR은 닫을 수 있습니다.
- **실제 개인정보와 비밀값을 올리지 마세요.** 놓치거나 잘못 가린 사례는 같은 모양의 가짜 값으로 적어 주세요. 취약점은 [SECURITY.md](SECURITY.md)를 따라 주세요.
- **시험을 먼저 추가하고 모두 통과시켜 주세요.**

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

검출 규칙은 조정용 데이터(`bench/templates/tune.txt`)로만 고칩니다. 시험용 데이터의 결과를 보고 규칙을 맞추지 않습니다.

보내 주신 코드에는 이 저장소와 같은 Apache-2.0이 적용됩니다.
