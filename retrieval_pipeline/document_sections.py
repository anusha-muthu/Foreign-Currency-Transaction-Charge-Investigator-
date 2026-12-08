# import hashlib
# import json
# from pathlib import Path


# ROOT = Path(__file__).resolve().parents[1]
# KB = ROOT / "knowledge-base"
# CLEANED = (KB / "cleaned").resolve()


# def get_card_policy_section(document_id, original_page):
#     if (
#         isinstance(original_page, bool)
#         or not isinstance(original_page, int)
#         or original_page < 1
#     ):
#         raise ValueError("Original page must be a positive integer.")

#     sources = json.loads(
#         (KB / "sources.json").read_text(encoding="utf-8-sig")
#     )

#     matches = [
#         source for source in sources
#         if source["document_id"] == document_id
#     ]

#     if len(matches) != 1:
#         raise ValueError("Unknown or duplicate document ID.")

#     source = matches[0]

#     if not (
#         source["approval_status"] == "APPROVED"
#         and source["cleaned_review_status"] == "APPROVED"
#         and source["ingestion_hold"] is False
#     ):
#         raise ValueError("Card policy is not approved for retrieval.")

#     original = (KB / source["filename"]).resolve()
#     if original.parent != KB.resolve():
#         raise ValueError("Unexpected original-document location.")

#     if hashlib.sha256(original.read_bytes()).hexdigest() != source["file_hash"]:
#         raise ValueError("Original PDF hash mismatch.")

#     path = (KB / source["ingestion_file"]).resolve()
#     if path.parent != CLEANED:
#         raise ValueError("Unexpected cleaned-document location.")

#     content = path.read_bytes()
#     if (
#         hashlib.sha256(content).hexdigest()
#         != source["ingestion_file_hash"]
#     ):
#         raise ValueError("Reviewed document hash mismatch.")

#     document = json.loads(content.decode("utf-8-sig"))

#     if (
#         document["document_id"] != document_id
#         or document["original_filename"] != source["filename"]
#         or document["source_reference"] != source["source_reference"]
#     ):
#         raise ValueError("Document identity mismatch.")

#     page_numbers = [
#         page["original_page"] for page in document["pages"]
#     ]

#     if (
#         not document["pages"]
#         or page_numbers != source["retained_pdf_pages"]
#         or len(page_numbers) != len(set(page_numbers))
#     ):
#         raise ValueError("Invalid original-page mapping.")

#     if original_page not in page_numbers:
#         raise ValueError("Page is outside the reviewed content.")

#     page = next(
#         page for page in document["pages"]
#         if page["original_page"] == original_page
#     )

#     return {
#         "document_id": document_id,
#         "document_title": source["title"],
#         "issuer": source.get("issuer"),
#         "original_page": original_page,
#         "text": page["text"],
#         "source_reference": source["source_reference"],
#         "policy_version": source.get("version"),
#         "effective_from": source.get("effective_from"),
#         "effective_to": source.get("effective_to"),
#         "product_name": source.get("product_name"),
#         "card_products": source.get("card_products", []),
#         "category": source.get("category"),
#         "applicability_notes": source.get("applicability_notes"),
#         "specialist_review_required_for": source.get(
#             "specialist_review_required_for", []
#         ),
#     }