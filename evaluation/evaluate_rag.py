import json
import sys
from pathlib import Path


# --------------------------------------------------
# Project Root
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(PROJECT_ROOT))


# --------------------------------------------------
# Import RAG
# --------------------------------------------------

from ai.rag import get_retrieved_documents


# --------------------------------------------------
# Load Evaluation Dataset
# --------------------------------------------------

DATASET_FILE = (
    PROJECT_ROOT
    / "evaluation"
    / "evaluation_dataset.json"
)

with open(
    DATASET_FILE,
    "r",
    encoding="utf-8"
) as file:

    dataset = json.load(file)


# --------------------------------------------------
# Evaluation Settings
# --------------------------------------------------

K = 3


# --------------------------------------------------
# Calculate Precision@K
# --------------------------------------------------

def precision_at_k(
    retrieved_sections,
    relevant_sections,
    k
):

    retrieved = retrieved_sections[:k]

    relevant_count = 0

    for section in retrieved:

        if section in relevant_sections:

            relevant_count += 1

    if k == 0:

        return 0.0

    return relevant_count / k


# --------------------------------------------------
# Calculate Recall@K
# --------------------------------------------------

def recall_at_k(
    retrieved_sections,
    relevant_sections,
    k
):

    retrieved = retrieved_sections[:k]

    relevant_count = 0

    for section in retrieved:

        if section in relevant_sections:

            relevant_count += 1

    if len(relevant_sections) == 0:

        return 0.0

    return relevant_count / len(relevant_sections)


# --------------------------------------------------
# Calculate Reciprocal Rank
# --------------------------------------------------

def reciprocal_rank(
    retrieved_sections,
    relevant_sections
):

    for index, section in enumerate(
        retrieved_sections,
        start=1
    ):

        if section in relevant_sections:

            return 1 / index

    return 0.0


# --------------------------------------------------
# Extract Section Name
# --------------------------------------------------

def get_section_name(document):

    lines = document.strip().splitlines()

    if len(lines) > 0:

        return lines[0].strip()

    return ""


# --------------------------------------------------
# Run Evaluation
# --------------------------------------------------

precision_scores = []

recall_scores = []

reciprocal_rank_scores = []


print()
print("=" * 60)
print("BUILDPLAN AI - RAG RETRIEVAL EVALUATION")
print("=" * 60)


for item in dataset:

    question = item["question"]

    relevant_sections = item["relevant_sections"]


    # ----------------------------------------------
    # Retrieve Documents
    # ----------------------------------------------

    retrieved_documents = get_retrieved_documents(
        question,
        top_k=K
    )


    retrieved_sections = []

    for document in retrieved_documents:

        section_name = get_section_name(
            document["document"]
        )

        retrieved_sections.append(
            section_name
        )


    # ----------------------------------------------
    # Calculate Metrics
    # ----------------------------------------------

    precision = precision_at_k(
        retrieved_sections,
        relevant_sections,
        K
    )

    recall = recall_at_k(
        retrieved_sections,
        relevant_sections,
        K
    )

    rr = reciprocal_rank(
        retrieved_sections,
        relevant_sections
    )


    precision_scores.append(
        precision
    )

    recall_scores.append(
        recall
    )

    reciprocal_rank_scores.append(
        rr
    )


    # ----------------------------------------------
    # Display Result
    # ----------------------------------------------

    print()
    print("Question:")
    print(question)

    print()
    print("Expected:")
    print(relevant_sections)

    print()
    print("Retrieved:")
    print(retrieved_sections)

    print(
        f"\nPrecision@{K}: {precision:.2f}"
    )

    print(
        f"Recall@{K}: {recall:.2f}"
    )

    print(
        f"Reciprocal Rank: {rr:.2f}"
    )

    print("-" * 60)


# --------------------------------------------------
# Calculate Average Metrics
# --------------------------------------------------

mean_precision = (
    sum(precision_scores)
    / len(precision_scores)
)

mean_recall = (
    sum(recall_scores)
    / len(recall_scores)
)

mean_mrr = (
    sum(reciprocal_rank_scores)
    / len(reciprocal_rank_scores)
)


# --------------------------------------------------
# Final Results
# --------------------------------------------------

print()
print("=" * 60)
print("FINAL RAG EVALUATION RESULTS")
print("=" * 60)

print(
    f"Mean Precision@{K}: "
    f"{mean_precision:.3f}"
)

print(
    f"Mean Recall@{K}: "
    f"{mean_recall:.3f}"
)

print(
    f"Mean Reciprocal Rank (MRR): "
    f"{mean_mrr:.3f}"
)

print("=" * 60)