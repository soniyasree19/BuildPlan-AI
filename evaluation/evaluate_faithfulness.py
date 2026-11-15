import json
import sys
from pathlib import Path

import ollama


# --------------------------------------------------
# PROJECT PATH
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(PROJECT_ROOT))


# --------------------------------------------------
# IMPORT BUILDPLAN AI RAG FUNCTIONS
# --------------------------------------------------

from ai.rag import (
    get_retrieved_documents
)

from ai.planner import (
    generate_rag_suggestions
)


# --------------------------------------------------
# MODEL
# --------------------------------------------------

MODEL_NAME = "qwen2.5:3b"


# --------------------------------------------------
# LOAD DATASET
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
# FAITHFULNESS CHECK
# --------------------------------------------------

def check_faithfulness(
    question,
    answer,
    context
):

    prompt = f"""
You are evaluating a Retrieval-Augmented Generation
(RAG) system.

Your task is to determine whether the generated answer
is supported by the provided knowledge base.

QUESTION:
{question}

KNOWLEDGE BASE:
{context}

GENERATED ANSWER:
{answer}

Rules:

1. Check whether the answer is supported by the
   knowledge base.

2. Do not use outside knowledge.

3. If the answer contains information that is not
   supported by the knowledge base, mark it as
   NOT FAITHFUL.

4. If the answer is completely supported by the
   knowledge base, mark it as FAITHFUL.

Return ONLY JSON using this format:

{{
    "faithful": true,
    "reason": "Short explanation"
}}

or

{{
    "faithful": false,
    "reason": "Short explanation"
}}
"""

    response = ollama.chat(
        model=MODEL_NAME,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    raw_response = (
        response["message"]["content"]
        .strip()
    )

    try:

        result = json.loads(raw_response)

        return result

    except Exception:

        return {
            "faithful": False,
            "reason": (
                "The evaluator did not return "
                "valid JSON."
            )
        }


# --------------------------------------------------
# EVALUATION
# --------------------------------------------------

print("=" * 60)

print(
    "BUILDPLAN AI - FAITHFULNESS EVALUATION"
)

print("=" * 60)


faithful_count = 0
unfaithful_count = 0


for item in dataset:

    question = item["question"]

    print("\nQuestion:")
    print(question)


    # --------------------------------------------------
    # RETRIEVE KNOWLEDGE
    # --------------------------------------------------

    retrieved_documents = (
        get_retrieved_documents(
            question,
            top_k=3
        )
    )


    context = "\n\n".join(
        item["document"]
        for item in retrieved_documents
    )


    # --------------------------------------------------
    # GENERATE ANSWER
    # --------------------------------------------------

    answer = generate_rag_suggestions(
        question
    )


    print("\nGenerated Answer:")
    print(answer)


    # --------------------------------------------------
    # CHECK FAITHFULNESS
    # --------------------------------------------------

    evaluation = check_faithfulness(
        question=question,
        answer=answer,
        context=context
    )


    print("\nFaithfulness Result:")

    if evaluation.get("faithful") is True:

        print("PASS - Faithful")

        faithful_count += 1

    else:

        print("FAIL - Not Faithful")

        unfaithful_count += 1


    print(
        "Reason:",
        evaluation.get(
            "reason",
            "No reason provided."
        )
    )


    print("-" * 60)


# --------------------------------------------------
# FINAL RESULTS
# --------------------------------------------------

total_questions = len(dataset)


faithfulness_rate = (
    faithful_count / total_questions
)


print("\n")

print("=" * 60)

print(
    "FINAL FAITHFULNESS RESULTS"
)

print("=" * 60)


print(
    f"Total Questions: "
    f"{total_questions}"
)


print(
    f"Faithful Answers: "
    f"{faithful_count}"
)


print(
    f"Unfaithful Answers: "
    f"{unfaithful_count}"
)


print(
    f"Faithfulness Rate: "
    f"{faithfulness_rate:.3f}"
)


print("=" * 60)