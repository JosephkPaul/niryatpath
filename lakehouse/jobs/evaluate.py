"""Asks the evaluation questions on Databricks and lets MLflow judge the answers.

A small assistant for comparison: AI Search finds the notes, a model on Databricks writes the answer. The real assistant of
the app does more. This job shows what search and model alone can do, and whether a new model or index makes it better.
"""

from __future__ import annotations

import argparse
import re

import mlflow
from databricks.ai_search.client import AISearchClient
from mlflow.deployments import get_deploy_client
from mlflow.entities import Document, SpanType
from mlflow.genai.scorers import Guidelines, RetrievalGroundedness, scorer
from niryat_lakehouse.questions import load_questions

parser = argparse.ArgumentParser()
parser.add_argument("--index", required=True)
parser.add_argument("--experiment", required=True)
parser.add_argument("--model", default="databricks-claude-haiku-5-5")
parser.add_argument("--limit", type=int, default=30)
arguments = parser.parse_args()

mlflow.set_experiment(arguments.experiment)
index = AISearchClient(disable_notice=True).get_index(index_name=arguments.index)
models = get_deploy_client("databricks")

PROMPT = """You help Indian exporters with the India-EU trade agreement. Answer in at most 120 words, only from the notes.
If the notes do not answer the question, say so. Name the note in brackets after each fact.

Notes:
{notes}"""


@mlflow.trace(span_type=SpanType.RETRIEVER)
def find_notes(question: str) -> list[Document]:
    columns = ["id", "title", "heading", "text"]
    found = index.similarity_search(query_text=question, columns=columns, num_results=5, query_type="HYBRID")
    rows = found["result"].get("data_array", [])
    return [
        Document(id=r[0], page_content=f"{r[1]}. {r[2]}\n{r[3]}", metadata={"doc_uri": r[0]}) for r in rows
    ]


@mlflow.trace
def answer(question: str) -> str:
    notes = "\n\n".join(f"[{note.id}] {note.page_content}" for note in find_notes(question))
    messages = [
        {"role": "system", "content": PROMPT.format(notes=notes)},
        {"role": "user", "content": question},
    ]
    reply = models.predict(endpoint=arguments.model, inputs={"messages": messages, "max_tokens": 2000})
    content = reply["choices"][0]["message"]["content"]
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content if part.get("type") == "text")


@scorer
def facts_found(outputs: str, expectations: dict) -> float:
    """The same check as in our own evaluation: every expected fact is a regular expression."""
    facts = expectations["facts"]
    return sum(bool(re.search(fact, outputs, re.IGNORECASE)) for fact in facts) / len(facts)


questions = [question for question in load_questions() if question.get("facts")][: arguments.limit]
result = mlflow.genai.evaluate(
    data=[{"inputs": {"question": q["question"]}, "expectations": {"facts": q["facts"]}} for q in questions],
    predict_fn=answer,
    scorers=[
        facts_found,
        RetrievalGroundedness(),
        Guidelines(
            name="no_promise", guidelines="The answer must not promise a date on which the agreement starts."
        ),
    ],
)
print(result.metrics)
