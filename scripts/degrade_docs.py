"""Create scanned-style image PDFs/PNGs from synthetic PDFs."""

import argparse
import io
import random
from pathlib import Path

import fitz
from PIL import Image, ImageEnhance, ImageFilter


def degrade(source: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    with fitz.open(source) as pdf:
        for index, page in enumerate(pdf, start=1):
            pix = page.get_pixmap(dpi=120, alpha=False)
            image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
            image = image.rotate(random.choice([-1.2, -0.6, 0.6, 1.2]), expand=True, fillcolor="white")
            image = ImageEnhance.Contrast(image).enhance(0.72).filter(ImageFilter.GaussianBlur(0.25))
            noise = Image.effect_noise(image.size, 7)
            image = Image.blend(image, noise, 0.08).convert("RGB")
            image.save(output_dir / f"{source.stem}_page{index}.png", optimize=True)
            image.save(output_dir / f"{source.stem}_page{index}.jpg", quality=72, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=Path("tests/fixtures/synthetic_docs"))
    parser.add_argument("--output", type=Path, default=Path("tests/fixtures/degraded_docs"))
    args = parser.parse_args()
    for source in sorted(args.input.glob("*.pdf")):
        degrade(source, args.output)
    print(f"Generated degraded documents in {args.output}")


if __name__ == "__main__":
    main()
