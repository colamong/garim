"""`python -m bench generate|latency`"""

import argparse
import json

from bench import generate, latency

COMMANDS = {"generate": generate.run, "latency": latency.run}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bench")
    parser.add_argument("command", choices=COMMANDS)
    command = parser.parse_args().command
    print(json.dumps(COMMANDS[command](), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
