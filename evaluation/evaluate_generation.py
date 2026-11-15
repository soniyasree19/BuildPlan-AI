import json
import sys
from pathlib import Path

# --------------------------------------------------
# PROJECT PATH
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(PROJECT_ROOT))


# --------------------------------------------------
# IMPORT BUILDPLAN AI FUNCTIONS
# --------------------------------------------------

from ai.planner import generate_rag_suggestions


# --------------------------------------------------
# LOAD EVALUATION DATASET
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
# GENERATION EVALUATION
# --------------------------------------------------

print("=" * 60)
print("BUILDPLAN AI - GENERATION EVALUATION")
print("=" * 60)


successful_answers = 0
failed_answers = 0


for item in dataset:

    question = item["question"]

    print("\nQuestion:")
    print(question)

    print("\nAI Answer:")

    try:

        answer = generate_rag_suggestions(
            question
        )

        print(answer)

        # Check whether an answer was generated
        if answer and answer.strip():

            successful_answers += 1

            print("\nStatus: PASS")

        else:

            failed_answers += 1

            print("\nStatus: FAIL")

    except Exception as e:

        failed_answers += 1

        print("\nStatus: FAIL")

        print("Error:")
        print(e)

    print("-" * 60)


# --------------------------------------------------
# FINAL RESULTS
# --------------------------------------------------

total_questions = len(dataset)

generation_success_rate = (
    successful_answers / total_questions
)


print("\n")
print("=" * 60)
print("FINAL GENERATION EVALUATION RESULTS")
print("=" * 60)

print(
    f"Total Questions: {total_questions}"
)

print(
    f"Successful Answers: {successful_answers}"
)

print(
    f"Failed Answers: {failed_answers}"
)

print(
    f"Generation Success Rate: "
    f"{generation_success_rate:.3f}"
)

print("=" * 60)