"""Send ONE real request to Gemini with the settings from .env and print the result.

    python tools/gemini_check.py            # connection test (tiny request)
    python tools/gemini_check.py --ask "What does a sigmoid score mean?"

The API key is never printed. Exit code 0 = Gemini answered, 1 = it did not.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.gemini_client import GeminiClient  # noqa: E402
from config.settings import load_settings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ask", default="", help="ask a question with an empty session context")
    a = ap.parse_args(argv)
    s = load_settings()
    print(f"Model: {s.gemini_model} · thinking level: {s.gemini_thinking_level} · timeout {s.gemini_timeout_s} s")
    print(f"API key: {'present (hidden)' if s.gemini_configured else 'MISSING - add GEMINI_API_KEY to .env'}")
    client = GeminiClient(s)
    r = client.ask(a.ask, {"note": "no analysis session (command-line test)"}) if a.ask else client.test_connection()
    if r.ok:
        print(f"[ OK ] Real Gemini answer in {r.latency_ms} ms (attempts: {r.attempts}):")
        print(r.text)
        return 0
    print(f"[FAIL] {r.status.value}: {r.message}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
