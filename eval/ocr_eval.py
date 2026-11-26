"""Measure OCR character error rate against synthetic ground-truth text."""

import argparse
import json
from pathlib import Path

import pytesseract
from PIL import Image


def distance(left: str, right: str) -> int:
    previous = list(range(len(right) + 1))
    for i, char_left in enumerate(left, start=1):
        current = [i]
        for j, char_right in enumerate(right, start=1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (char_left != char_right)))
        previous = current
    return previous[-1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--degraded", type=Path, default=Path("tests/fixtures/degraded_docs"))
    parser.add_argument("--ground-truth", type=Path, default=Path("tests/fixtures/synthetic_docs"))
    parser.add_argument("--output", type=Path, default=Path("docs/phase3/ocr_baseline.md"))
    args = parser.parse_args()
    rows = []
    for image_path in sorted(args.degraded.glob("*.png")):
        source_pdf = image_path.name.split("_page", 1)[0] + ".pdf"
        truth_file = args.ground_truth / f"{source_pdf[:-4]}.ground_truth.json"
        if not truth_file.exists():
            continue
        truth = json.loads(truth_file.read_text(encoding="utf-8"))["source_text"]
        text = pytesseract.image_to_string(Image.open(image_path)).strip()
        cer = distance(truth, text) / max(1, len(truth))
        rows.append((image_path.name, cer, len(truth), len(text)))
    lines = ["# OCR baseline", "", "Measured character error rates on the degraded synthetic fixture set.", "", "| File | CER | Ground-truth chars | OCR chars |", "|---|---:|---:|---:|"]
    lines += [f"| `{name}` | {cer:.4f} | {truth_len} | {ocr_len} |" for name, cer, truth_len, ocr_len in rows]
    if rows:
        lines.append("")
        lines.append(f"Mean CER: {sum(row[1] for row in rows) / len(rows):.4f}")
    else:
        lines.append("| No degraded fixtures found | — | — | — |")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
