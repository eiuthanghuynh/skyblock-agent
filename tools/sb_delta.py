#!/usr/bin/env python3
"""Manage realtime Session Delta entries in profile/state.md."""

import argparse
import datetime
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STATE_PATH = Path(__file__).resolve().parent.parent / "profile" / "state.md"
HEADER_RE = re.compile(r"(## Session Delta[^\n]*\n)(.*?)(?=\n## |\Z)", re.S)


def main():
    parser = argparse.ArgumentParser(description="Add/list/clear Session Delta in profile/state.md")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="Append a realtime update")
    p_add.add_argument("text", nargs="+")
    sub.add_parser("list", help="Show active deltas")
    sub.add_parser("clear", help="Clear all deltas")

    args = parser.parse_args()
    if not STATE_PATH.exists():
        print("profile/state.md not found. Run tools/sb_sync.py first.", file=sys.stderr)
        sys.exit(1)

    content = STATE_PATH.read_text(encoding="utf-8")
    m = HEADER_RE.search(content)
    if not m:
        print("Session Delta section not found in profile/state.md.", file=sys.stderr)
        sys.exit(1)

    lines = [ln.strip() for ln in m.group(2).splitlines() if ln.strip().startswith("- ")]

    if args.cmd == "list":
        print("\n".join(lines) if lines else "_None_")
        return

    if args.cmd == "clear":
        new_body = "_None_\n"
    else:
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        lines.append(f"- [{ts}] {' '.join(args.text).strip()}")
        new_body = "\n".join(lines) + "\n"

    updated = content[: m.start(2)] + new_body + content[m.end(2) :]
    STATE_PATH.write_text(updated, encoding="utf-8")
    print(new_body.strip())


if __name__ == "__main__":
    main()
