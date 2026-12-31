import argparse
import json
from pathlib import Path

from .check import check


def main():
    parser = argparse.ArgumentParser(description="Check a bracket STEP file against a Text-to-Structure problem.")
    parser.add_argument("design", type=Path)
    parser.add_argument("--problem", type=Path, default=Path("problem.json"))
    parser.add_argument("--out", type=Path, help="also write the report here")
    args = parser.parse_args()
    report = check(args.problem, args.design)
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
