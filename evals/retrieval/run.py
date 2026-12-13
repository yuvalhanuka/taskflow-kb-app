"""Retrieval evaluation: `uv run python -m evals.retrieval.run`."""

import logging
from statistics import fmean

from pydantic import BaseModel, Field

from evals.retrieval.metrics import precision, recall
from evals.shared.datasets import load_jsonl
from evals.shared.kb_environment import open_test_environment
from evals.shared.reporting import LIST_SEPARATOR, format_table, save_report
from services.kb.kb_service import KbService, build_search_service
from src.schemas.config import config


class RetrievalCase(BaseModel):
    """A question with the articles that help answer it."""

    id: str
    question: str
    relevant_articles: list[str] = Field(min_length=1, max_length=8)


Retrieved = list[tuple[RetrievalCase, list[str]]]


def retrieve(kb: KbService, cases: list[RetrievalCase], k: int) -> Retrieved:
    """Search every question with the app's hybrid search."""
    search = build_search_service(kb, k)
    return [(case, search.search_articles(case.question)) for case in cases]


def summarize(k: int, retrieved: Retrieved) -> dict[str, object]:
    """Average precision and recall over the questions."""
    return {
        "k": k,
        "precision@k": fmean(precision(ids, case.relevant_articles) for case, ids in retrieved),
        "recall@k": fmean(recall(ids, case.relevant_articles) for case, ids in retrieved),
    }


def detail_rows(k: int, retrieved: Retrieved) -> list[dict[str, object]]:
    """Build the rows saved to CSV."""
    return [
        {
            "question": case.question,
            "k": k,
            "relevant_articles": LIST_SEPARATOR.join(case.relevant_articles),
            "retrieved_articles": LIST_SEPARATOR.join(ids),
        }
        for case, ids in retrieved
    ]


def main() -> None:
    """Run the evaluation for every configured k, print the table and save the details."""
    logging.basicConfig(level=logging.WARNING)
    cases = load_jsonl(config.evals.retrieval_dataset, RetrievalCase)
    with open_test_environment() as environment:
        by_k = {k: retrieve(environment.kb, cases, k) for k in config.evals.k_values}
    results = [row for k, hits in by_k.items() for row in detail_rows(k, hits)]
    summary = [summarize(k, hits) for k, hits in by_k.items()]
    folder = save_report(
        "retrieval", results, summary, k_values=config.evals.k_values, questions=len(cases)
    )
    print(f"\n{format_table(summary)}\n\nSaved to {folder}")


if __name__ == "__main__":
    main()
