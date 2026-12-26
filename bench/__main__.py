"""`python -m bench generate|accuracy|latency`"""

import argparse
import json

from bench import accuracy, generate, latency


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bench")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("generate", help="합성 데이터를 만들고 해시를 기록한다")
    commands.add_parser("latency", help="1KB 입력의 지연을 잰다")
    measure = commands.add_parser("accuracy", help="정밀도와 재현율을 잰다")
    measure.add_argument("--split", choices=["tune", "test"], default="test")
    arguments = parser.parse_args()

    match arguments.command:
        case "generate":
            result = generate.run()
        case "latency":
            result = latency.run()
        case "accuracy":
            result = accuracy.run(arguments.split)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
