"""`python -m bench latency`"""

import argparse
import json

from bench import latency


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bench")
    parser.add_argument("command", choices=["latency"])
    parser.parse_args()
    print(json.dumps(latency.run(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
