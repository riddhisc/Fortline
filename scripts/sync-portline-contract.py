"""Sync Portline's contract and schemas to contracts/vendor/portline/."""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "contracts" / "vendor" / "portline"
MANIFEST = DEST / "SHA256SUMS"


def _manifest_lines() -> list[str]:
    lines = []
    for path in sorted(DEST.rglob("*"), key=lambda p: p.relative_to(DEST).as_posix()):
        if path.is_file() and path != MANIFEST:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            lines.append(f"{digest}  {path.relative_to(DEST).as_posix()}")
    return lines


def _check_manifest() -> int:
    if not MANIFEST.exists():
        print(f"Contract check FAILED: pinned checksum manifest is missing: {MANIFEST}", file=sys.stderr)
        return 1
    expected = [line.strip() for line in MANIFEST.read_text(encoding="utf-8").splitlines() if line.strip()]
    actual = _manifest_lines()
    if expected != actual:
        print("Contract check FAILED: vendored Portline contract checksum differs from SHA256SUMS.", file=sys.stderr)
        return 1
    print(f"Contract check PASSED: sibling Portline checkout absent; vendored checksum matches {MANIFEST}")
    return 0


def find_portline_contracts_dir() -> Path | None:
    candidates = []
    configured = os.environ.get("PORTLINE_DIR")
    if configured:
        candidates.append(Path(configured) / "contracts")
    candidates.extend(
        [
            ROOT.parent / "portline" / "contracts",
            ROOT.parent / "portline-project" / "portline" / "contracts",
        ]
    )
    for candidate in candidates:
        if candidate.exists() and (candidate / "openapi.json").exists():
            return candidate
    return None


def sync_contracts(check_only: bool = False) -> int:
    src = find_portline_contracts_dir()
    if not src:
        if check_only:
            return _check_manifest()
        print("Portline source contracts directory not found.", file=sys.stderr)
        return 1

    DEST.mkdir(parents=True, exist_ok=True)
    mismatches: list[str] = []

    # Walk all files in source
    for root, _, files in os.walk(src):
        for f in files:
            src_file = Path(root) / f
            rel = src_file.relative_to(src)
            dest_file = DEST / rel
            if not dest_file.exists() or not filecmp.cmp(src_file, dest_file, shallow=False):
                mismatches.append(str(rel))
                if not check_only:
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dest_file)

    if check_only:
        if mismatches:
            print(f"Contract check FAILED: {len(mismatches)} files out of date:", file=sys.stderr)
            for m in mismatches:
                print(f"  - {m}", file=sys.stderr)
            return 1
        print(f"Contract check PASSED: Pinned Portline contracts at {DEST} match {src}")
        return 0

    print(f"Synced {len(mismatches)} updated/new contract files from {src} to {DEST}")
    MANIFEST.write_text("\n".join(_manifest_lines()) + "\n", encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync or verify Portline contract.")
    parser.add_argument("--check", action="store_true", help="Fail if pinned contracts are out of date")
    args = parser.parse_args()
    return sync_contracts(check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
