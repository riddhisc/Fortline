"""Turn the spec markdown into a Word document."""

import re
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "NEXUS-AI-Cursor-Build-Spec.md"
TARGETS = [
    ROOT / "docs" / "NEXUS AI Cursor Build Spec (updated).docx",
    Path(r"C:\Users\riddh\Downloads\NEXUS AI Cursor Build Spec (updated).docx"),
]


def add_runs(paragraph, text: str) -> None:
    parts = re.split(r"(`[^`]+`|\*\*[^*]+\*\*)", text)
    for part in parts:
        if not part:
            continue
        if part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(10)
        elif part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        else:
            paragraph.add_run(part)


def main() -> None:
    document = Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        if line.startswith("# "):
            document.add_heading(line[2:].strip(), level=0)
        elif line.startswith("## "):
            document.add_heading(line[3:].strip(), level=1)
        elif line.startswith("### "):
            document.add_heading(line[4:].strip(), level=2)
        elif line.startswith("```"):
            block: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].startswith("```"):
                block.append(lines[index])
                index += 1
            paragraph = document.add_paragraph()
            run = paragraph.add_run("\n".join(block))
            run.font.name = "Consolas"
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
        elif line.startswith("|") and index + 1 < len(lines) and re.match(r"^\|\s*-+", lines[index + 1]):
            rows = []
            while index < len(lines) and lines[index].startswith("|"):
                cells = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
                rows.append(cells)
                index += 1
            header, body = rows[0], rows[2:]
            table = document.add_table(rows=1, cols=len(header))
            table.style = "Table Grid"
            for cell, text in zip(table.rows[0].cells, header, strict=False):
                cell.text = text
            for row in body:
                cells = table.add_row().cells
                for cell, text in zip(cells, row, strict=False):
                    cell.text = text
            document.add_paragraph()
            continue
        elif line.startswith("- "):
            paragraph = document.add_paragraph(style="List Bullet")
            add_runs(paragraph, line[2:].strip())
        else:
            paragraph = document.add_paragraph()
            add_runs(paragraph, line.strip())
        index += 1
    for target in TARGETS:
        target.parent.mkdir(parents=True, exist_ok=True)
        document.save(target)
        print(target)


if __name__ == "__main__":
    main()
