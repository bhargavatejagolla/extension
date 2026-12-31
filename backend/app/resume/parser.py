from pathlib import Path
import fitz  # PyMuPDF
from docx import Document


def extract_text_from_file(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        parts: list[str] = []
        with fitz.open(str(file_path)) as doc:
            for page in doc:
                parts.append(page.get_text("text"))
        return "\n".join(parts).strip()

    if suffix == ".docx":
        doc = Document(str(file_path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()

    raise ValueError(f"Unsupported resume format: {suffix}. Use PDF or DOCX.")
