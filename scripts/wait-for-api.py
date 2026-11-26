"""Poll Fortline /health and /ready until the API is ready."""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request


def _check(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Wait for Fortline API /health and /ready.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument("--interval", type=float, default=1.0)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        if _check(f"{base}/health") and _check(f"{base}/ready"):
            print(f"Fortline API is ready at {base}")
            return 0
        time.sleep(args.interval)

    print(f"Timed out after {args.timeout}s waiting for {base}/health and {base}/ready", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
