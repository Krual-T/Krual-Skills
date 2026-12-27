#!/usr/bin/env python3
"""Reject unbounded repository searches before they consume the context window."""

from __future__ import annotations

import re
import sys


def should_block(command: str) -> bool:
    text = command.strip()
    if not re.search(r"(^|\s)rg(?:\s|$)", text):
        return False
    has_scope = bool(re.search(r"\s(?:-g|--glob|-l|-m|--max-count)\b", text))
    has_limit = bool(re.search(r"\|\s*(?:head|sed)\b", text))
    return not (has_scope or has_limit)


def main() -> int:
    command = " ".join(sys.argv[1:])
    if should_block(command):
        print("scope rg searches with -l/-g/-m or a bounded output pipe", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
