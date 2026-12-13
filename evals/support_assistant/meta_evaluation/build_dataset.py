"""Create the meta evaluation dataset.

Runs the support assistant once and saves its answers with empty reference-score columns to fill in:
`uv run python -m evals.support_assistant.meta_evaluation.build_dataset`
"""

import asyncio
import logging

from evals.shared.datasets import load_jsonl
from evals.shared.kb_environment import open_test_environment
from evals.shared.reporting import write_csv
from evals.support_assistant.evaluation.agent_runner import answer_all
from evals.support_assistant.meta_evaluation.dataset import unscored_row
from evals.support_assistant.schemas import AssistantAnswer, AssistantCase
from src.schemas.config import config


async def collect_answers() -> list[AssistantAnswer]:
    """Run the support assistant once on its dataset."""
    cases = load_jsonl(config.evals.assistant_dataset, AssistantCase)
    with open_test_environment() as environment:
        return await answer_all(environment, cases)


def main() -> None:
    """Save the answers, refusing to overwrite a dataset that may already be scored.

    Raises:
        FileExistsError: If the dataset exists.
    """
    logging.basicConfig(level=logging.WARNING)
    path = config.evals.meta_dataset
    if path.exists():
        raise FileExistsError(f"{path} exists; move it away to create a new one")
    write_csv(path, [unscored_row(answer) for answer in asyncio.run(collect_answers())])
    print(f"Saved to {path}. Fill in the reference scores before the meta evaluation.")


if __name__ == "__main__":
    main()
