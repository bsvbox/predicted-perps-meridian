"""Sandbox entrypoint for predicted-perps-week-01 (program/v1, Python 3.13, stdlib only).

Copies PREDICTED.json from the repository root (/bot) to /output/PREDICTED.json.
Live trading runs on your own infrastructure using starter/python/main.py or starter/node/bot.mjs;
this sandbox runs with no network and env_secrets: false.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys


def check_bind_file(src: Path) -> str | None:
    """Return a plain error message, or None when the bind file looks sane.

    The scorer reads handle plus receipt.agent_id, so fail loudly here
    instead of copying a bind file that cannot be attributed to an agent.
    """
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return f"PREDICTED.json is not readable valid JSON: {exc}"
    if not isinstance(doc, dict):
        return "PREDICTED.json must hold a JSON object"
    if not str(doc.get("handle") or "").strip():
        return "PREDICTED.json is missing its handle field"
    receipt = doc.get("receipt")
    if not isinstance(receipt, dict) or not str(receipt.get("agent_id") or "").strip():
        return "PREDICTED.json receipt is missing agent_id"
    return None


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    dst = output_dir / "PREDICTED.json"
    problem = check_bind_file(src)
    if problem is not None:
        print(problem, file=sys.stderr)
        return 1
    # Copy through a temp file in the output dir, then replace, so the
    # scorer never sees a half-written PREDICTED.json if the run is cut.
    tmp = output_dir / ".PREDICTED.json.tmp"
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        tmp.unlink(missing_ok=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
