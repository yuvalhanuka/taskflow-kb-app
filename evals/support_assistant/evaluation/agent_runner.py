"""Run the real support assistant on evaluation questions."""

import re
from functools import partial

from langchain_core.messages import AnyMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from evals.shared.concurrency import run_all
from evals.shared.kb_environment import EvalEnvironment
from evals.support_assistant.schemas import AssistantAnswer, AssistantCase
from services.feedback.feedback_memory import build_feedback_memory
from services.gaps.gap_repository import GapRepository
from services.gaps.gap_service import GapService
from services.kb.kb_service import build_search_service
from services.shared.sqlite import SqliteDb
from src.schemas.config import config
from src.support_assistant.agent import build_support_assistant
from src.support_assistant.schemas import AssistantDeps

_RESULT_HEADER = re.compile(r"^\[(kb-\d+)\] title:", re.MULTILINE)


def read_article_ids(messages: list[AnyMessage]) -> list[str]:
    """Collect the articles the agent saw in its kb_query results."""
    texts = [m.text for m in messages if isinstance(m, ToolMessage) and m.name == "kb_query"]
    return list(dict.fromkeys(_RESULT_HEADER.findall("\n".join(texts))))


def _build_deps(environment: EvalEnvironment, case_id: str) -> AssistantDeps:
    """Create agent services whose database belongs to one question only."""
    db = SqliteDb(environment.workdir / f"{case_id}.db")
    return AssistantDeps(
        search=build_search_service(environment.kb),
        gaps=GapService(GapRepository(db), environment.kb),
        memory=build_feedback_memory(db, "support_assistant"),
    )


async def _answer(environment: EvalEnvironment, case: AssistantCase) -> AssistantAnswer:
    """Ask one question in a new chat."""
    agent = build_support_assistant(_build_deps(environment, case.id), InMemorySaver())
    result = await agent.ainvoke(
        {"messages": [HumanMessage(case.question)]},
        config={
            "configurable": {"thread_id": case.id},
            "recursion_limit": config.agents.recursion_limit,
        },
    )
    messages = result["messages"]
    return AssistantAnswer(
        **case.model_dump(),
        agent_output=messages[-1].text.strip(),
        read_articles=read_article_ids(messages),
    )


async def answer_all(
    environment: EvalEnvironment, cases: list[AssistantCase]
) -> list[AssistantAnswer]:
    """Run the agent on every question.

    Returns:
        The answers, without failed runs.
    """
    return await run_all(cases, partial(_answer, environment))
