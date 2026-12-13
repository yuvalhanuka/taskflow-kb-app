"""Builds the services behind the API and connects them."""

from dataclasses import dataclass

from services.agents.agent_runner import AgentRunner
from services.agents.factory import build_agent_runner
from services.changes.change_feed_service import ChangeFeedService
from services.changes.change_repository import ChangeRepository
from services.changes.gap_change_service import GapChangeService
from services.chat.thread_repository import ThreadRepository
from services.feedback.feedback_memory import FeedbackMemory, build_feedback_memory
from services.gaps.gap_repository import GapRepository
from services.gaps.gap_service import GapService
from services.kb.kb_service import KbService, build_kb_service, build_search_service
from services.kb.search_service import SearchService
from services.proposals.conflict_service import ConflictService
from services.proposals.proposal_repository import ProposalRepository
from services.shared.sqlite import SqliteDb
from src.kb_editor.schemas import EditorDeps
from src.schemas import AgentName
from src.schemas.config import config
from src.support_assistant.schemas import AssistantDeps


@dataclass
class Container:
    """Services used by the API."""

    kb: KbService
    search: SearchService
    proposals: ProposalRepository
    changes: ChangeRepository
    threads: ThreadRepository
    runner: AgentRunner
    feed: ChangeFeedService
    gaps: GapService
    memories: dict[AgentName, FeedbackMemory]


async def build_container() -> Container:
    """Build the real services and connect the listeners that start the KB editor."""
    db = SqliteDb(config.paths.sqlite)
    kb = build_kb_service(db)
    kb.bootstrap(config.paths.seed_articles)
    search = build_search_service(kb)
    gaps = GapService(GapRepository(db), kb)
    proposals, changes, threads = ProposalRepository(db), ChangeRepository(db), ThreadRepository(db)
    threads.fail_interrupted_runs()
    assistant_memory = build_feedback_memory(db, "support_assistant")
    editor_memory = build_feedback_memory(db, "kb_editor")
    runner = await build_agent_runner(
        AssistantDeps(search, gaps, assistant_memory),
        EditorDeps(kb, search, proposals, editor_memory, changes, threads, gaps),
    )
    kb.subscribe(ConflictService(proposals, runner).on_articles_changed)
    gaps.subscribe(GapChangeService(changes, runner).on_gap_flagged)
    feed = ChangeFeedService(config.feed.changelog_url, changes, runner)
    memories: dict[AgentName, FeedbackMemory] = {
        "support_assistant": assistant_memory,
        "kb_editor": editor_memory,
    }
    return Container(kb, search, proposals, changes, threads, runner, feed, gaps, memories)
