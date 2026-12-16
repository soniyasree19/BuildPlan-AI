
"""BuildPlan AI - construction knowledge base using Gemini embeddings and ChromaDB."""

import logging
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

import chromadb
from dotenv import load_dotenv
from google import genai

load_dotenv()

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

KNOWLEDGE_FILE = PROJECT_ROOT / "knowledge" / "construction_basics.txt"
CHROMA_PATH = str(PROJECT_ROOT / "chroma_db")

EMBEDDING_MODEL = "gemini-embedding-001"
COLLECTION_NAME = "buildplan_knowledge"

MAX_CHUNK_CHARS = 1200
MIN_CHUNK_CHARS = 80
MAX_DISTANCE = 0.7
BATCH_SIZE = 5

DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


def load_knowledge():
    if not KNOWLEDGE_FILE.exists():
        raise FileNotFoundError(
            f"Knowledge file not found: {KNOWLEDGE_FILE}"
        )
    return KNOWLEDGE_FILE.read_text(encoding="utf-8")


def _split_long(chunk):
    if len(chunk) <= MAX_CHUNK_CHARS:
        return [chunk]

    parts, current = [], ""

    for sentence in re.split(r"(?<=[.!?])\s+", chunk):
        if current and len(current) + 1 + len(sentence) > MAX_CHUNK_CHARS:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()

    if current:
        parts.append(current)

    return parts


def create_chunks(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    sections = [
        section.strip()
        for section in re.split(r"\n\s*\n", text)
        if section.strip()
    ]

    merged, carry = [], ""

    for section in sections:
        if carry:
            section = f"{carry}\n{section}"

        if len(section) < MIN_CHUNK_CHARS:
            carry = section
        else:
            merged.append(section)
            carry = ""

    if carry:
        if merged:
            merged[-1] = f"{merged[-1]}\n{carry}"
        else:
            merged.append(carry)

    chunks = []

    for chunk in merged:
        chunks.extend(_split_long(chunk))

    return chunks


def load_and_chunk_knowledge():
    return create_chunks(load_knowledge())


def create_embeddings(texts, prefix=DOCUMENT_PREFIX):
    """Generate Gemini embeddings in small batches."""

    if not client:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    embeddings = []

    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]

        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=[prefix + text for text in batch],
        )

        embeddings.extend(
            item.values for item in response.embeddings
        )

    return embeddings


def create_embedding(text, prefix=DOCUMENT_PREFIX):
    return create_embeddings([text], prefix)[0]


@lru_cache(maxsize=1)
def _get_client():
    return chromadb.PersistentClient(path=CHROMA_PATH)


def create_vector_database():
    chunks = load_and_chunk_knowledge()

    if not chunks:
        raise ValueError(f"Knowledge file is empty: {KNOWLEDGE_FILE}")

    database = _get_client()

    try:
        database.delete_collection(COLLECTION_NAME)
    except Exception:
        logger.debug("No existing collection to delete.")

    collection = database.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    embeddings = create_embeddings(chunks, DOCUMENT_PREFIX)

    collection.add(
        ids=[f"chunk_{i}" for i in range(len(chunks))],
        documents=chunks,
        embeddings=embeddings,
        metadatas=[
            {"chunk": i, "source": KNOWLEDGE_FILE.name}
            for i in range(len(chunks))
        ],
    )

    logger.info("Knowledge base built with %d chunks.", len(chunks))

    return collection


def _get_collection():
    try:
        collection = _get_client().get_collection(COLLECTION_NAME)
    except Exception:
        collection = None

    if collection is None or collection.count() == 0:
        logger.info("Knowledge base is empty - building it now.")
        collection = create_vector_database()

    return collection


def retrieve_knowledge(query, top_k=3):
    collection = _get_collection()

    query_embedding = create_embedding(query, QUERY_PREFIX)

    return collection.query(
        query_embeddings=[query_embedding],
        n_results=max(1, min(top_k, collection.count())),
    )


def get_retrieved_documents(query, top_k=3, max_distance=MAX_DISTANCE):
    results = retrieve_knowledge(query, top_k)

    documents = results["documents"][0]
    distances = results["distances"][0]

    retrieved = []

    for document, distance in zip(documents, distances):
        if max_distance is not None and distance > max_distance:
            continue

        retrieved.append({
            "document": document,
            "distance": distance,
        })

    return retrieved


def get_relevant_context(query, top_k=3, max_distance=MAX_DISTANCE):
    retrieved = get_retrieved_documents(
        query, top_k, max_distance
    )

    return "\n\n".join(
        item["document"] for item in retrieved
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    create_vector_database()

    if len(sys.argv) > 1:
        question = " ".join(sys.argv[1:])

        for item in get_retrieved_documents(
            question, top_k=5, max_distance=None
        ):
            print(
                f"\n[distance {item['distance']:.3f}]\n"
                f"{item['document'][:300]}"
            )
