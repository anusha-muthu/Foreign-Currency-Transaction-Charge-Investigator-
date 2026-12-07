import argparse
import json
import re
from pathlib import Path

import pdfplumber


def tidy_extracted_text(text):
    """Apply basic whitespace cleanup without rewriting instructions."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def prepare_documents(knowledge_base):
    register_path = knowledge_base / "sources.json"
    sources = json.loads(
        register_path.read_text(encoding="utf-8-sig")
    )

    output_folder = knowledge_base / "cleaned"
    output_folder.mkdir(parents=True, exist_ok=True)

    for source in sources:
        document_id = source["document_id"]
        pdf_path = knowledge_base / source["filename"]
        output_path = output_folder / f"{document_id}.pages.json"

        if output_path.exists():
            raise FileExistsError(
                f"Draft already exists; not overwriting: {output_path}"
            )

        pages = []

        with pdfplumber.open(pdf_path) as pdf:
            # Use selected pages when recorded; otherwise extract all pages.
            page_numbers = source.get("retained_pdf_pages")

            if page_numbers is None:
                page_numbers = list(range(1, len(pdf.pages) + 1))

            for original_page in page_numbers:
                if (
                    type(original_page) is not int
                    or not 1 <= original_page <= len(pdf.pages)
                ):
                    raise ValueError(
                        f"{document_id}: invalid page {original_page}"
                    )

                page = pdf.pages[original_page - 1]
                text = tidy_extracted_text(page.extract_text() or "")

                if not text:
                    raise ValueError(
                        f"{document_id}, page {original_page}: "
                        "no text extracted. Check the PDF; "
                        "a scanned page may require OCR."
                    )

                pages.append({
                    "original_page": original_page,
                    "text": text,
                })

        document = {
            "document_id": document_id,
            "original_filename": source["filename"],
            "source_reference": source["source_reference"],
            "pages": pages,
        }

        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        print(
            f"{document_id} | Pages: {len(pages)} "
            f"| Draft: {output_path.name}"
        )

    print(f"\nDrafts saved to: {output_folder}")
    print("Review each draft against its original PDF.")
    print("Existing cleaned files and sources.json were not modified.")
    print("No embeddings generated or database writes performed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Extract PDF pages into JSON drafts for review."
    )
    parser.add_argument(
        "--knowledge-base",
        type=Path,
        default=Path(__file__).resolve().parent / "knowledge-base",
    )
    args = parser.parse_args()

    prepare_documents(args.knowledge_base.resolve())