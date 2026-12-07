"""Retrieval helpers for approved card-policy documents."""

import hashlib
import json
import math
import os
from datetime import date
from pathlib import Path

from iat_common.db import OracleDB
from iat_common.models.database import IATDBConfig
from iat_rag_retrieval.models import RetrievalQueryConfig
from iat_rag_retrieval.retriever import IATRAGRetriever

from local_embeddings import LocalQwenEmbeddings


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "knowledge-base"
CLEANED = (KB / "cleaned").resolve()

TABLE = "CARD_POLICY_EMBEDDINGS"

# Match this to the database user your workshop README authorizes.
USER = "IAT"


def read_sources():
    sources = json.loads(
        (KB / "sources.json").read_text(encoding="utf-8-sig")
    )

    ids = [source["document_id"] for source in sources]
    if not sources or len(ids) != len(set(ids)):
        raise ValueError("Empty source register or duplicate document IDs.")

    return sources


def get_approved_source(document_id):
    matches = [
        source for source in read_sources()
        if source["document_id"] == document_id
    ]

    if len(matches) != 1:
        raise ValueError("Unknown or duplicate document ID.")

    source = matches[0]
    if not (
        source.get("approval_status") == "APPROVED"
        and source.get("cleaned_review_status") == "APPROVED"
        and source.get("ingestion_hold") is False
    ):
        raise ValueError("Card policy is not approved for retrieval.")

    return source


def get_card_policy_section(document_id, original_page):
    """Return one complete reviewed page with citation metadata."""
    if (
        isinstance(original_page, bool)
        or not isinstance(original_page, int)
        or original_page < 1
    ):
        raise ValueError("Original page must be a positive integer.")

    source = get_approved_source(document_id)

    original = (KB / source["filename"]).resolve()
    if original.parent != KB.resolve():
        raise ValueError("Unexpected original-document location.")

    if hashlib.sha256(original.read_bytes()).hexdigest() != source["file_hash"]:
        raise ValueError("Original PDF hash mismatch.")

    path = (KB / source["ingestion_file"]).resolve()
    if path.parent != CLEANED:
        raise ValueError("Unexpected cleaned-document location.")

    content = path.read_bytes()
    if (
        hashlib.sha256(content).hexdigest()
        != source["ingestion_file_hash"]
    ):
        raise ValueError("Reviewed document hash mismatch.")

    document = json.loads(content.decode("utf-8-sig"))

    if (
        document["document_id"] != document_id
        or document["original_filename"] != source["filename"]
        or document["source_reference"] != source["source_reference"]
    ):
        raise ValueError("Document identity mismatch.")

    pages = document["pages"]
    page_numbers = [page["original_page"] for page in pages]

    if (
        not pages
        or page_numbers != source["retained_pdf_pages"]
        or len(page_numbers) != len(set(page_numbers))
    ):
        raise ValueError("Invalid original-page mapping.")

    matches = [
        page for page in pages
        if page["original_page"] == original_page
    ]
    if len(matches) != 1:
        raise ValueError("Requested page is not in the reviewed document.")

    return {
        "document_id": document_id,
        "document_title": source["title"],
        "issuer": source.get("issuer"),
        "original_page": original_page,
        "text": matches[0]["text"],
        "source_reference": source["source_reference"],
        "policy_version": source.get("version"),
        "effective_from": source.get("effective_from"),
        "effective_to": source.get("effective_to"),
        "product_name": source.get("product_name"),
        "card_products": source.get("card_products", []),
        "category": source.get("category"),
        "applicability_notes": source.get("applicability_notes"),
        
    }


def get_card_fee_rules(card_product, transaction_type, policy_date):
    """Return one reviewed, structured fee rule effective on policy_date."""
    try:
        requested_date = date.fromisoformat(policy_date)
    except (TypeError, ValueError):
        raise ValueError("policy_date must use YYYY-MM-DD format.")

    candidates = []

    for source in read_sources():
        if not (
            source.get("approval_status") == "APPROVED"
            and source.get("cleaned_review_status") == "APPROVED"
            and source.get("ingestion_hold") is False
        ):
            continue

        effective_from = source.get("effective_from")
        effective_to = source.get("effective_to")

        if not effective_from:
            continue

        start = date.fromisoformat(effective_from)
        end = date.fromisoformat(effective_to) if effective_to else None

        if requested_date < start or (end and requested_date > end):
            continue

        for rule in source.get("fee_rules", []):
            if (
                rule.get("card_product", "").casefold()
                == card_product.casefold()
                and rule.get("transaction_type", "").upper()
                == transaction_type.upper()
            ):
                candidates.append((source, rule))

    if len(candidates) != 1:
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": (
                "No unique approved fee rule matches the card product, "
                "transaction type, and policy date."
            ),
        }

    source, rule = candidates[0]
    page_number = rule.get("original_page")

    # Also validate the cited page and its source-file hashes.
    page = get_card_policy_section(source["document_id"], page_number)

    required = (
        "fee_percent",
        "fee_basis",
        "fixed_fee",
        "rounding_rule",
    )
    if any(rule.get(field) is None for field in required):
        raise ValueError("Fee rule is missing required fields.")

    return {
        "status": "FOUND",
        "card_product": card_product,
        "transaction_type": transaction_type.upper(),
        "fee_percent": str(rule["fee_percent"]),
        "fee_basis": rule["fee_basis"],
        "fixed_fee": str(rule["fixed_fee"]),
        "fee_currency": rule.get("fee_currency", "account_currency"),
        "rounding_rule": rule["rounding_rule"],
        "document_id": source["document_id"],
        "document_title": source["title"],
        "original_page": page_number,
        "source_reference": source["source_reference"],
        "effective_from": source["effective_from"],
        "effective_to": source.get("effective_to"),
        "evidence_text": page["text"],
        "other_fees": str(rule.get("other_fees", "0.00")),
    }


def build_query_config(question, query_vector, limit):
    return RetrievalQueryConfig(
        query=f"""
            SELECT
                id AS CHUNK_ID,
                text AS CONTENT,
                1 - VECTOR_DISTANCE(
                    embedding,
                    TO_VECTOR(:query_vector, 1024, FLOAT32),
                    COSINE
                ) AS SCORE,
                metadata AS METADATA
            FROM {TABLE}
            ORDER BY SCORE DESC, CHUNK_ID
            FETCH FIRST :result_limit ROWS ONLY
        """,
        params={
            "query_vector": json.dumps(query_vector),
            "result_limit": limit,
        },
        id_col="CHUNK_ID",
        content_col="CONTENT",
        score_col="SCORE",
        additional_metadata_cols=["METADATA"],
        retrieval_source="Demo_Card_Policy",
        retrieval_method="semantic",
    )


def decode_metadata(value):
    if hasattr(value, "read"):
        value = value.read()

    if isinstance(value, (str, bytes, bytearray)):
        value = json.loads(value)

    if not isinstance(value, dict):
        raise TypeError("Expected a JSON metadata object.")

    return value


async def search_card_policy(question, limit=3):
    """Search the dedicated card-policy vector table."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must not be empty.")

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 5
    ):
        raise ValueError("Result limit must be an integer from 1 to 5.")

    for name in ("IAT_IT_USER", "IAT_IT_PASSWORD", "IAT_IT_DSN"):
        if not os.environ.get(name):
            raise RuntimeError(f"Setup: missing {name}. See README.md.")

    if os.environ["IAT_IT_USER"].upper() != USER:
        raise RuntimeError(f"Use the authorized database user: {USER}.")

    query_vector = await LocalQwenEmbeddings().aembed_query(
        question.strip()
    )

    if (
        len(query_vector) != 1024
        or not all(math.isfinite(float(value)) for value in query_vector)
        or not any(query_vector)
    ):
        raise ValueError(
            "Expected a finite, nonzero 1024-dimensional query vector."
        )

    database = OracleDB(
        config=IATDBConfig(
            user=os.environ["IAT_IT_USER"],
            password=os.environ["IAT_IT_PASSWORD"],
            dsn=os.environ["IAT_IT_DSN"],
            min_pool_size=1,
            max_pool_size=2,
        ),
        auth_config=None,
    )

    try:
        identity = await database.dql(
            """
            SELECT USER AS USERNAME,
                   SYS_CONTEXT('USERENV', 'CON_NAME') AS CONTAINER_NAME
            FROM dual
            """,
            {},
        )

        if (
            identity["USERNAME"].iloc[0] != USER
            or identity["CONTAINER_NAME"].iloc[0] != "FREEPDB1"
        ):
            raise RuntimeError(f"Use {USER} in FREEPDB1.")

        query_config = build_query_config(
            question.strip(),
            query_vector,
            limit,
        )

        results = await IATRAGRetriever(
            db=database
        ).fetch_result_single_retrieval(query_config)

        passages = []
        for result in results:
            metadata = decode_metadata(
                result.result_metadata["METADATA"]
            )

            # Don't return stale or unapproved rows from the vector table.
            if not (
                metadata.get("approval_status") == "APPROVED"
                and metadata.get("cleaned_review_status") == "APPROVED"
                and metadata.get("ingestion_hold") is False
            ):
                continue

            passages.append({
                "chunk_id": result.id,
                "text": result.content,
                "similarity_score": result.score,
                "document_id": metadata.get("document_id"),
                "document_title": metadata.get("title"),
                "original_page": metadata.get("page_number"),
                "source_reference": metadata.get("source_reference"),
                "issuer": metadata.get("issuer"),
                "product_name": metadata.get("product_name"),
                "card_products": metadata.get("card_products", []),
                "effective_from": metadata.get("effective_from"),
                "effective_to": metadata.get("effective_to"),
                "approval_status": metadata.get("approval_status"),
            })

        return {
            "status": "CANDIDATES" if passages else "INSUFFICIENT_EVIDENCE",
            "results": passages,
        }

    finally:
        if not await database.close(force=True):
            print("Warning: database pool cleanup reported a failure.")






# """Semantic retrieval for reviewed card-policy documents."""

# import json
# import math
# import os

# from iat_common.db import OracleDB
# from iat_common.models.database import IATDBConfig
# from iat_rag_retrieval.models import RetrievalQueryConfig
# from iat_rag_retrieval.retriever import IATRAGRetriever

# from local_embeddings import LocalQwenEmbeddings


# USER = "IT_SUPPORT_WORKSHOP"
# TABLE = "CARD_POLICY_EMBEDDINGS"


# def build_query_config(question, query_vector, limit):
#     return RetrievalQueryConfig(
#         query=f"""
#             SELECT
#                 id AS CHUNK_ID,
#                 text AS CONTENT,
#                 1 - VECTOR_DISTANCE(
#                     embedding,
#                     TO_VECTOR(:query_vector, 1024, FLOAT32),
#                     COSINE
#                 ) AS SCORE,
#                 metadata AS METADATA
#             FROM {TABLE}
#             ORDER BY SCORE DESC, CHUNK_ID
#             FETCH FIRST :result_limit ROWS ONLY
#         """,
#         params={
#             "query_vector": json.dumps(query_vector),
#             "result_limit": limit,
#         },
#         id_col="CHUNK_ID",
#         content_col="CONTENT",
#         score_col="SCORE",
#         additional_metadata_cols=["METADATA"],
#         retrieval_source="card_policy_oracle",
#         retrieval_method="semantic",
#     )


# def decode_metadata(value):
#     if hasattr(value, "read"):
#         value = value.read()
#     if isinstance(value, (str, bytes, bytearray)):
#         value = json.loads(value)
#     if not isinstance(value, dict):
#         raise TypeError("Expected a JSON metadata object.")
#     return value


# async def search_card_policy(question, limit=3):
#     if not isinstance(question, str) or not question.strip():
#         raise ValueError("Question must not be empty.")

#     if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5:
#         raise ValueError("Result limit must be an integer from 1 to 5.")

#     for name in ("IAT_IT_USER", "IAT_IT_PASSWORD", "IAT_IT_DSN"):
#         if not os.environ.get(name):
#             raise RuntimeError(f"Setup: missing {name}. See README.md.")

#     if os.environ["IAT_IT_USER"].upper() != USER:
#         raise RuntimeError(f"Use {USER}; this database user is required.")

#     query_vector = await LocalQwenEmbeddings().aembed_query(
#         question.strip()
#     )

#     if (
#         len(query_vector) != 1024
#         or not all(math.isfinite(float(value)) for value in query_vector)
#         or not any(query_vector)
#     ):
#         raise ValueError(
#             "Expected a finite, nonzero 1024-dimensional query vector."
#         )

#     database = OracleDB(
#         config=IATDBConfig(
#             user=os.environ["IAT_IT_USER"],
#             password=os.environ["IAT_IT_PASSWORD"],
#             dsn=os.environ["IAT_IT_DSN"],
#             min_pool_size=1,
#             max_pool_size=2,
#         ),
#         auth_config=None,
#     )

#     try:
#         identity = await database.dql(
#             """
#             SELECT USER AS USERNAME,
#                    SYS_CONTEXT('USERENV', 'CON_NAME') AS CONTAINER_NAME
#             FROM dual
#             """,
#             {},
#         )

#         if (
#             identity["USERNAME"].iloc[0] != USER
#             or identity["CONTAINER_NAME"].iloc[0] != "FREEPDB1"
#         ):
#             raise RuntimeError(f"Use {USER} in FREEPDB1.")

#         query_config = build_query_config(
#             question.strip(),
#             query_vector,
#             limit,
#         )
#         results = await IATRAGRetriever(
#             db=database
#         ).fetch_result_single_retrieval(query_config)

#         passages = []
#         for result in results:
#             metadata = decode_metadata(
#                 result.result_metadata["METADATA"]
#             )

#             passages.append({
#                 "chunk_id": result.id,
#                 "text": result.content,
#                 "similarity_score": result.score,
#                 "document_id": metadata.get("document_id"),
#                 "document_title": metadata.get("title"),
#                 "original_page": metadata.get("page_number"),
#                 "source_reference": metadata.get("source_reference"),
#                 "product_name": metadata.get("product_name"),
#                 "card_products": metadata.get("card_products", []),
#                 "effective_from": metadata.get("effective_from"),
#                 "effective_to": metadata.get("effective_to"),
#                 "approval_status": metadata.get("approval_status"),
#             })

#         return {
#             "status": "CANDIDATES" if passages else "INSUFFICIENT_EVIDENCE",
#             "results": passages,
#         }

#     finally:
#         if not await database.close(force=True):
#             print("Warning: database pool cleanup reported a failure.")