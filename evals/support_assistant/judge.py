"""LLM judge of the support assistant's answers."""

from functools import partial

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from evals.shared.concurrency import run_all
from evals.support_assistant.judge_prompts import JUDGE_INPUT, JUDGE_PROMPT
from evals.support_assistant.metrics import score_verdict
from evals.support_assistant.schemas import AssistantAnswer, JudgedAnswer, JudgeVerdict
from services.kb.kb_service import KbService


def format_articles(kb: KbService, article_ids: list[str]) -> str:
    """Render the full articles the agent read.

    Raises:
        ValueError: If an article is not in the test KB.
    """
    blocks = []
    for article_id in article_ids:
        article = kb.get_article(article_id)
        if article is None:
            raise ValueError(f"{article_id} is not in the test KB")
        blocks.append(f"[{article.id}] {article.title} | {article.updated_at}\n{article.body}")
    return "\n\n---\n\n".join(blocks) or "The assistant read no articles."


async def _judge(model: BaseChatModel, kb: KbService, answer: AssistantAnswer) -> JudgedAnswer:
    """Judge one answer."""
    prompt = JUDGE_INPUT.format(
        articles=format_articles(kb, answer.read_articles),
        question=answer.question,
        expected_output=answer.expected_output,
        answer=answer.agent_output,
    )
    messages = [SystemMessage(JUDGE_PROMPT), HumanMessage(prompt)]
    output = await model.with_structured_output(JudgeVerdict).ainvoke(messages)
    verdict = JudgeVerdict.model_validate(output)
    return JudgedAnswer(answer=answer, verdict=verdict, scores=score_verdict(verdict, answer))


async def judge_all(
    model: BaseChatModel, kb: KbService, answers: list[AssistantAnswer]
) -> list[JudgedAnswer]:
    """Judge every answer.

    Returns:
        The judged answers, without failed calls.
    """
    return await run_all(answers, partial(_judge, model, kb))
