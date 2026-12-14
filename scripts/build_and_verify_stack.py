#!/usr/bin/env python
"""Build the React frontend, then verify the full stack is deployable.

Owner decision 2026-12-05 section 4: *"Deployment scripts build React before
declaring the application ready."*

WHY A SCRIPT RATHER THAN A README STEP
--------------------------------------
The defect this exists to prevent is not "someone forgot the documented
step" - it is that forgetting it used to be INVISIBLE. The server fell back
to the pre-React vanilla application, so a stale or absent build looked
exactly like a successful deployment, and it stayed that way through a full
round of verification. A documented step that nobody runs produces the same
outcome as no step at all.

This script fails loudly instead:

1. Build the React application with Vite.
2. Assert the build produced an entry point and hashed assets.
3. Assert the entry point REFERENCES those assets, so a half-written build
   is caught rather than served.
4. Report the build's identity, so a stale artefact is visible as stale.

It deliberately does NOT start the server, deploy, or touch a database: its
single job is to answer "is there a real, current frontend build to serve?"

Exit code 0 = the stack has a frontend to serve. Non-zero = it does not.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REACT_SRC = ROOT / "frontend"
BUILD_DIR = ROOT / "frontend" / "dist"
ENTRY = BUILD_DIR / "index.html"


def fail(message: str) -> None:
    print(f"\nFAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def run_build() -> None:
    if not (REACT_SRC / "package.json").is_file():
        fail(f"no React project at {REACT_SRC}")
    if not (REACT_SRC / "node_modules").is_dir():
        fail(
            f"dependencies are not installed at {REACT_SRC / 'node_modules'}.\n"
            f"  Run: cd frontend && npm install"
        )
    print(f"building React application in {REACT_SRC} ...")
    result = subprocess.run(
        ["npm", "run", "build"],
        cwd=REACT_SRC,
        capture_output=True,
        text=True,
        shell=sys.platform == "win32",
    )
    if result.returncode != 0:
        print(result.stdout[-4000:])
        print(result.stderr[-4000:], file=sys.stderr)
        fail("the Vite build failed - see the output above")
    tail = [ln for ln in result.stdout.splitlines() if ln.strip()][-4:]
    for line in tail:
        print(f"  {line}")


def verify_build() -> dict[str, str]:
    """Check the BUILD, not just the directory.

    An empty `dist/` is a directory that exists and serves nothing, and a
    truncated write leaves an `index.html` that names assets which are not
    there. Both would pass a bare existence check.
    """
    if not BUILD_DIR.is_dir():
        fail(f"no build directory at {BUILD_DIR}")
    if not ENTRY.is_file():
        fail(f"build directory exists but has no index.html: {BUILD_DIR}")

    html = ENTRY.read_text(encoding="utf-8")
    referenced = re.findall(r'(?:src|href)="(/app/assets/[^"]+)"', html)
    if not referenced:
        fail(
            "index.html references no built assets. A Vite production build "
            "emits hashed module and stylesheet files; their absence means "
            "this is not a production build."
        )

    missing = []
    for ref in referenced:
        asset = BUILD_DIR / ref.removeprefix("/app/")
        if not asset.is_file():
            missing.append(ref)
    if missing:
        fail(
            "index.html references assets that do not exist "
            f"(an incomplete build): {missing}"
        )

    print(f"\n  entry point : {ENTRY}")
    print(f"  assets      : {len(referenced)} referenced, all present")
    identity = {}
    for ref in sorted(referenced):
        asset = BUILD_DIR / ref.removeprefix("/app/")
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()[:16]
        size = asset.stat().st_size
        print(f"    {digest}  {size:>9,} B  {ref}")
        identity[ref] = digest
    return identity


def main() -> int:
    print("=" * 70)
    print("Full-stack build readiness")
    print("=" * 70)
    run_build()
    verify_build()
    built_at = datetime.fromtimestamp(
        ENTRY.stat().st_mtime, tz=timezone.utc
    ).astimezone()
    print(f"\n  built at    : {built_at.isoformat(timespec='seconds')}")
    print("\nREADY: a current React build is present and complete.")
    print("The server will mount it at /app and /health/ready will report")
    print("frontend_build=pass. Start it with DB_NAME, DB_USER and")
    print("SECRETS_DIR set.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
