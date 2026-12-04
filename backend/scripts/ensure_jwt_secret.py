"""Make sure backend/.env has a strong JWT_SECRET (called by start_app.bat).

JWT_SECRET signs the login tokens. If it's missing, empty or shorter than 32
characters, a new random one is written into backend/.env (an existing
JWT_SECRET line is replaced, other lines are kept). Changing the secret signs
everyone out, so an existing good secret is never touched.

    python scripts\\ensure_jwt_secret.py
"""
from __future__ import annotations

import re
import secrets
import sys
from pathlib import Path

ENV = Path(__file__).resolve().parents[1] / ".env"
LINE_RE = re.compile(r"^JWT_SECRET=(.*)$", re.MULTILINE)
MIN_LEN = 32


def main() -> int:
    if not ENV.exists():
        print(f"{ENV} not found - create it from .env.example first.")
        return 1
    text = ENV.read_text(encoding="utf-8")
    m = LINE_RE.search(text)
    if m and len(m.group(1).strip()) >= MIN_LEN:
        return 0  # already good
    new_line = f"JWT_SECRET={secrets.token_urlsafe(48)}"
    if m:
        text = LINE_RE.sub(new_line, text, count=1)
    else:
        text = text.rstrip("\r\n") + "\n" + new_line + "\n"
    ENV.write_text(text, encoding="utf-8")
    print("       Generated a new JWT_SECRET in backend\\.env")
    return 0


if __name__ == "__main__":
    sys.exit(main())
