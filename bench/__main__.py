"""`python -m bench generate|accuracy|hold|latency|report|all`"""

import argparse
import json
from collections.abc import Callable

from bench import accuracy, generate, hold, latency, report

STEPS: dict[str, tuple[str, Callable[[], object]]] = {
    "generate": ("합성 데이터를 만들고 해시를 기록한다", generate.run),
    "accuracy": ("정밀도와 재현율을 잰다", lambda: accuracy.run("test")),
    "hold": ("스트리밍에서 붙잡은 글자 수를 잰다", hold.run),
    "latency": ("1KB 입력의 지연을 잰다", latency.run),
    "report": ("저장된 결과로 README의 표를 다시 만든다", report.run),
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bench")
    commands = parser.add_subparsers(dest="command", required=True)
    parsers = {name: commands.add_parser(name, help=text) for name, (text, _) in STEPS.items()}
    parsers["accuracy"].add_argument("--split", choices=["tune", "test"], default="test")
    commands.add_parser("all", help="위의 단계를 순서대로 모두 실행한다")
    arguments = parser.parse_args()

    if arguments.command == "all":
        for name, (text, run) in STEPS.items():
            print(f"{name}: {text}", flush=True)
            run()
        return
    if arguments.command == "accuracy":
        result = accuracy.run(arguments.split)
    else:
        result = STEPS[arguments.command][1]()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
