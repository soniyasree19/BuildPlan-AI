"""BuildPlan AI - construction knowledge base (RAG) using Ollama embeddings and ChromaDB.

Usage:
    python -m ai.rag                       # rebuild the knowledge base
    python -m ai.rag "your test question"  # rebuild, then show matches and distances
"""

import logging
import re
import sys
from functools import lru_cache
from pathlib import Path

import chromadb
import ollama

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Configuration
# --------------------------------------------------

# Paths are anchored to the project folder (the parent of the "ai" package),
# so they work no matter which directory the server is started from.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

KNOWLEDGE_FILE = PROJECT_ROOT / "knowledge" / "construction_basics.txt"
CHROMA_PATH = str(PROJECT_ROOT / "chroma_db")

EMBEDDING_MODEL = "nomic-embed-text:latest"
COLLECTION_NAME = "buildplan_knowledge"

# nomic-embed-text works best with these task prefixes.
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

MIN_CHUNK_CHARS = 80      # shorter sections (e.g. headings) are merged into the next one
MAX_CHUNK_CHARS = 1200    # longer sections are split at sentence boundaries

# Cosine distance cut-off (0 = identical, higher = less related). Matches farther
# than this are treated as "not in the knowledge base". Tune it by looking at the
# distances printed by:  python -m ai.rag "your question"
MAX_DISTANCE = 0.7


# --------------------------------------------------
# Load Knowledge
# --------------------------------------------------

def load_knowledge():

    if not KNOWLEDGE_FILE.exists():
        raise FileNotFoundError(
            f"Knowledge file not found: {KNOWLEDGE_FILE}"
        )

    return KNOWLEDGE_FILE.read_text(encoding="utf-8")


# --------------------------------------------------
# Create Knowledge Chunks
# --------------------------------------------------

def _split_long(chunk):
    """Split an over-long chunk at sentence boundaries."""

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

    # Windows files use \r\n, which would stop a plain "\n\n" split from working.
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    sections = [
        section.strip()
        for section in re.split(r"\n\s*\n", text)
        if section.strip()
    ]

    # Merge short sections (such as headings) into the section that follows,
    # so a heading never ends up as a useless chunk of its own.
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


# --------------------------------------------------
# Load and Chunk Knowledge
# --------------------------------------------------

def load_and_chunk_knowledge():

    return create_chunks(load_knowledge())


# --------------------------------------------------
# Create Embeddings
# --------------------------------------------------

def create_embeddings(texts, prefix=DOCUMENT_PREFIX):
    """Embed several texts in one call."""

    inputs = [prefix + text for text in texts]

    try:
        response = ollama.embed(model=EMBEDDING_MODEL, input=inputs)
        return response["embeddings"]

    except AttributeError:
        # Very old ollama package without embed()
        return [
            ollama.embeddings(model=EMBEDDING_MODEL, prompt=item)["embedding"]
            for item in inputs
        ]


def create_embedding(text, prefix=DOCUMENT_PREFIX):

    return create_embeddings([text], prefix)[0]


# --------------------------------------------------
# Vector Database
# --------------------------------------------------

@lru_cache(maxsize=1)
def _get_client():
    """One shared ChromaDB client instead of a new one on every query."""

    return chromadb.PersistentClient(path=CHROMA_PATH)


def create_vector_database():
    """Rebuild the collection from scratch so removed or edited text never lingers."""

    chunks = load_and_chunk_knowledge()

    if not chunks:
        raise ValueError(f"Knowledge file is empty: {KNOWLEDGE_FILE}")

    client = _get_client()

    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        logger.debug("No existing collection to delete.")

    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    collection.add(
        ids=[f"chunk_{index}" for index in range(len(chunks))],
        documents=chunks,
        embeddings=create_embeddings(chunks, DOCUMENT_PREFIX),
        metadatas=[
            {"chunk": index, "source": KNOWLEDGE_FILE.name}
            for index in range(len(chunks))
        ],
    )

    logger.info("Knowledge base built with %d chunks.", len(chunks))

    return collection


def _get_collection():
    """Return the collection, building it first if it is missing or empty."""

    try:
        collection = _get_client().get_collection(COLLECTION_NAME)
    except Exception:
        collection = None

    if collection is None or collection.count() == 0:
        logger.info("Knowledge base is empty - building it now.")
        collection = create_vector_database()

    return collection


# --------------------------------------------------
# Retrieve Knowledge
# --------------------------------------------------

def retrieve_knowledge(query, top_k=3):

    collection = _get_collection()

    return collection.query(
        query_embeddings=[create_embeddings([query], QUERY_PREFIX)[0]],
        n_results=max(1, min(top_k, collection.count())),
    )


# --------------------------------------------------
# Get Retrieved Documents
# --------------------------------------------------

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


# --------------------------------------------------
# Get Combined Context
# --------------------------------------------------

def get_relevant_context(query, top_k=3, max_distance=MAX_DISTANCE):
    """Joined text of the relevant chunks, or "" when nothing is close enough."""

    retrieved = get_retrieved_documents(query, top_k, max_distance)

    return "\n\n".join(item["document"] for item in retrieved)


if __name__ == "__main__":

    logging.basicConfig(level=logging.INFO)

    create_vector_database()

    if len(sys.argv) > 1:

        question = " ".join(sys.argv[1:])

        for item in get_retrieved_documents(question, top_k=5, max_distance=None):
            print(f"\n[distance {item['distance']:.3f}]\n{item['document'][:300]}")