"""Tools of the KB editor."""

import logging
from functools import partial

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, tool

from src.general_utils.feedback import build_feedback_tool
from src.general_utils.guard import guard_tool
from src.general_utils.kb_tools import build_kb_query_tool
from src.kb_editor.schemas import (
    ArticleChangeInput,
    ChangeDetailsInput,
    EditorContext,
    EditorDeps,
    ProposalInput,
    ReadArticleInput,
)
from src.kb_editor.validation import ProposalValidationError, build_items
from src.schemas.config import config
from src.schemas.product_change import ChangeSource
from src.schemas.proposal import ChangeType, Proposal, ProposalStatus

logger = logging.getLogger(__name__)


REFUSALS = (ProposalValidationError,)
CUT_NOTE = (
    "\n\nThe body is cut at character {end} of {total}. Before editing this article, "
    "read the rest: call read_article again with version={version} and offset={end}."
)


def read_article(deps: EditorDeps, article_id: str, version: int | None, offset: int = 0) -> str:
    """Return an article (live or a given version) as JSON, with a long body cut into parts.

    Raises:
        ProposalValidationError: If that article or version does not exist.
    """
    article = deps.kb.get_article(article_id, version)
    if article is None:
        raise ProposalValidationError(
            f"article {article_id} (version {version or 'live'}) not found"
        )
    end = offset + config.agents.read_limit_chars
    part = article.model_copy(update={"body": article.body[offset:end]}).model_dump_json(indent=2)
    if end >= len(article.body):
        return part
    return part + CUT_NOTE.format(end=end, total=len(article.body), version=article.version)


def save_proposal(
    deps: EditorDeps,
    ctx: EditorContext,
    rationale: str,
    items: list[ArticleChangeInput],
    creating: bool,
) -> str:
    """Validate the items and store the proposal for the context's change.

    Args:
        creating: True for propose_change, False for update_proposal.

    Raises:
        ProposalValidationError: If an item violates the proposal rules.
    """
    _check_can_save(deps, ctx, creating)
    changes = build_items(items, deps.kb, _created_ids(deps, ctx))
    deps.proposals.save(
        Proposal(change_id=ctx.change_id, trigger=ctx.trigger, rationale=rationale, items=changes)
    )
    logger.info("Proposal saved for %s with %d items", ctx.change_id, len(changes))
    ids = ", ".join(change.article_id for change in changes)
    return f"Proposal for {ctx.change_id} saved with {len(changes)} article change(s): {ids}."


def _created_ids(deps: EditorDeps, ctx: EditorContext) -> frozenset[str]:
    """Return the ids already assigned to create items of the stored proposal."""
    stored = deps.proposals.get(ctx.change_id)
    if stored is None:
        return frozenset()
    return frozenset(i.article_id for i in stored.items if i.change_type is ChangeType.CREATE)


def save_change_details(
    deps: EditorDeps,
    ctx: EditorContext,
    title: str,
    change_type: str,
    plans_affected: list[str],
    description: str,
) -> str:
    """Store the details of the context's manual change.

    Raises:
        ProposalValidationError: If the change is unknown or not a manual change.
    """
    change = deps.changes.get(ctx.change_id)
    if change is None:
        raise ProposalValidationError(f"product change {ctx.change_id} not found")
    if change.source is not ChangeSource.MANUAL:
        raise ProposalValidationError("only manual changes can be edited; this one is read-only")
    updates = {
        "title": title,
        "change_type": change_type,
        "plans_affected": plans_affected,
        "description": description,
    }
    deps.changes.upsert(change.model_copy(update=updates))
    deps.threads.rename(ctx.change_id, title)
    return f"Details of {ctx.change_id} saved."


def _check_can_save(deps: EditorDeps, ctx: EditorContext, creating: bool) -> None:
    """Refuse saves that conflict with the stored proposal state.

    Args:
        creating: True for propose_change, False for update_proposal.

    Raises:
        ProposalValidationError: If the proposal is approved, already exists when creating,
            or is missing when updating.
    """
    existing = deps.proposals.get(ctx.change_id)
    if existing is not None and existing.status is ProposalStatus.APPROVED:
        raise ProposalValidationError("the proposal was already approved and applied to the KB")
    if creating and existing is not None:
        raise ProposalValidationError("a proposal already exists - use update_proposal")
    if not creating and existing is None:
        raise ProposalValidationError("no proposal exists yet - use propose_change")


def _read_article_tool(deps: EditorDeps) -> BaseTool:
    """Create the read_article tool."""

    @tool("read_article", args_schema=ReadArticleInput)
    def read_article_tool(article_id: str, version: int | None = None, offset: int = 0) -> str:
        """Read the JSON of one article, including its version number.

        Use before proposing an update or delete, and again after an article changed. Copy
        the returned `version` into root_version of the item. Omit version for the live one.
        A long body comes in parts: keep reading with `offset` until nothing is cut.
        """
        action = partial(read_article, deps, article_id, version, offset)
        return guard_tool("read_article", action, REFUSALS)

    return read_article_tool


def _propose_tool(deps: EditorDeps) -> BaseTool:
    """Create the propose_change tool."""

    @tool(args_schema=ProposalInput)
    def propose_change(
        rationale: str, items: list[ArticleChangeInput], runtime: ToolRuntime[EditorContext]
    ) -> str:
        """Create the single proposal for this change with all article edits.

        Use once per change, after reading every affected article. For create items omit
        article_id (it is generated); for update and delete give the existing id. Fails if a
        proposal already exists (then use update_proposal) or if an item is invalid.
        """
        action = partial(save_proposal, deps, runtime.context, rationale, items, True)
        return guard_tool("propose_change", action, REFUSALS)

    return propose_change


def _update_tool(deps: EditorDeps) -> BaseTool:
    """Create the update_proposal tool."""

    @tool(args_schema=ProposalInput)
    def update_proposal(
        rationale: str, items: list[ArticleChangeInput], runtime: ToolRuntime[EditorContext]
    ) -> str:
        """Replace the existing proposal (full item list and rationale).

        Use for edits requested in chat and when an article changed under the proposal.
        Always send ALL items, not only the modified ones. Resend the generated article_id of a
        create item to keep it; omit it only for a newly added one. Fails if no proposal exists.
        """
        action = partial(save_proposal, deps, runtime.context, rationale, items, False)
        return guard_tool("update_proposal", action, REFUSALS)

    return update_proposal


def _details_tool(deps: EditorDeps) -> BaseTool:
    """Create the update_change_details tool."""

    @tool(args_schema=ChangeDetailsInput)
    def update_change_details(
        title: str,
        change_type: str,
        plans_affected: list[str],
        description: str,
        runtime: ToolRuntime[EditorContext],
    ) -> str:
        """Save the title, type, affected plans and description of this MANUAL change.

        Use only in a manual change, once the user gave you the details (call again to correct
        them). Send all four fields. Refused for changes that come from the release notes.
        """
        action = partial(
            save_change_details,
            deps,
            runtime.context,
            title,
            change_type,
            plans_affected,
            description,
        )
        return guard_tool("update_change_details", action, REFUSALS)

    return update_change_details


FEEDBACK_TOOL_DESCRIPTION = """Save reusable reviewer preferences to the shared memory.

Use after a rejection, a manual edit or chat feedback once you know what the reviewer
prefers. Write general rules, not facts about one change."""


def build_editor_tools(deps: EditorDeps) -> list[BaseTool]:
    """Create all KB editor tools."""
    return [
        build_kb_query_tool(deps.search, deps.gaps),
        _read_article_tool(deps),
        _details_tool(deps),
        _propose_tool(deps),
        _update_tool(deps),
        build_feedback_tool(deps.memory, FEEDBACK_TOOL_DESCRIPTION),
    ]
