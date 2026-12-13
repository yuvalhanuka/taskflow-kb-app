"""Unit tests of the KB editor tools (no LLM)."""

import re
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.changes.change_repository import ChangeRepository
from services.chat.thread_repository import ThreadKind, ThreadRepository
from services.proposals.proposal_repository import ProposalRepository
from services.shared.sqlite import SqliteDb
from src.general_utils.feedback import write_feedback
from src.general_utils.guard import guard_tool
from src.kb_editor.schemas import ArticleChangeInput, EditorContext, EditorDeps
from src.kb_editor.tools import (
    REFUSALS,
    build_editor_tools,
    read_article,
    save_change_details,
    save_proposal,
)
from src.kb_editor.validation import ProposalValidationError
from src.schemas import (
    ChangeSource,
    ChangeType,
    ProductChange,
    Proposal,
    ProposalStatus,
    Trigger,
)
from src.schemas.config import config
from tests.agents.agent_fakes import FakeGaps, FakeKb, FakeMemory, FakeSearch, make_article


@pytest.fixture
def deps(tmp_path: Path) -> EditorDeps:
    kb = FakeKb({"kb-001": make_article("kb-001", version=2)}, retired=["kb-009"])
    connection = SqliteDb(tmp_path / "t.db")
    return EditorDeps(
        kb=kb,  # type: ignore[arg-type]
        search=FakeSearch(),  # type: ignore[arg-type]
        proposals=ProposalRepository(connection),
        memory=FakeMemory(),  # type: ignore[arg-type]
        changes=ChangeRepository(connection),
        threads=ThreadRepository(connection),
        gaps=FakeGaps(),  # type: ignore[arg-type]
    )


def ctx(trigger: Trigger = Trigger.AUTO) -> EditorContext:
    return EditorContext("CHG-1", trigger)


def update(root: int = 2, body: str = "new body") -> ArticleChangeInput:
    return ArticleChangeInput(
        article_id="kb-001", change_type=ChangeType.UPDATE, root_version=root, body=body
    )


def create() -> ArticleChangeInput:
    return ArticleChangeInput(
        change_type=ChangeType.CREATE,
        title="New Feature",
        category="Automations",
        body="Body",
    )


def test_propose_update_stores_proposal_with_trigger(deps: EditorDeps) -> None:
    result = save_proposal(deps, ctx(Trigger.MANUAL), "why", [update()], creating=True)
    saved = deps.proposals.get("CHG-1")
    assert "saved" in result
    assert saved is not None and saved.trigger == Trigger.MANUAL and saved.rationale == "why"
    item = saved.items[0]
    assert item.root_version == 2 and item.new_article is not None
    assert item.new_article.url == "https://help.example/kb-001"
    assert item.new_article.title == "Title kb-001"


def test_update_with_stale_root_version_is_refused(deps: EditorDeps) -> None:
    with pytest.raises(ProposalValidationError, match="root_version 1 is not the live version"):
        save_proposal(deps, ctx(), "why", [update(root=1)], creating=True)
    assert not deps.proposals.exists("CHG-1")


def test_update_of_unknown_article_is_refused(deps: EditorDeps) -> None:
    item = ArticleChangeInput(article_id="kb-777", change_type=ChangeType.UPDATE, body="x")
    with pytest.raises(ProposalValidationError, match="not a live article"):
        save_proposal(deps, ctx(), "why", [item], creating=True)


def test_create_generates_id_url_and_zero_root(deps: EditorDeps) -> None:
    result = save_proposal(deps, ctx(), "why", [create()], creating=True)
    item = deps.proposals.get("CHG-1").items[0]  # type: ignore[union-attr]
    assert re.fullmatch(r"kb-[0-9a-f]{8}", item.article_id) and item.article_id in result
    assert item.root_version == 0 and item.change_type == ChangeType.CREATE
    assert item.new_article is not None and item.new_article.id == item.article_id
    assert item.new_article.url.endswith(f"{item.article_id}-new-feature")


def test_create_ignores_agent_supplied_id(deps: EditorDeps) -> None:
    item = create().model_copy(update={"article_id": "kb-001"})
    save_proposal(deps, ctx(), "why", [item], creating=True)
    assert deps.proposals.get("CHG-1").items[0].article_id != "kb-001"  # type: ignore[union-attr]


def test_revision_keeps_assigned_create_id(deps: EditorDeps) -> None:
    save_proposal(deps, ctx(), "why", [create()], creating=True)
    first = deps.proposals.get("CHG-1").items[0].article_id  # type: ignore[union-attr]
    revised = create().model_copy(update={"article_id": first, "body": "v2"})
    save_proposal(deps, ctx(), "again", [revised], creating=False)
    item = deps.proposals.get("CHG-1").items[0]  # type: ignore[union-attr]
    assert item.article_id == first and item.new_article.body == "v2"  # type: ignore[union-attr]


def test_generated_id_is_regenerated_on_clash(
    deps: EditorDeps, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = {"kb-aaaaaaaa": make_article("kb-aaaaaaaa")}
    deps.kb = FakeKb(live, retired=["kb-bbbbbbbb"])  # type: ignore[assignment]
    hexes = iter(["aaaaaaaa", "bbbbbbbb", "cccccccc"])
    monkeypatch.setattr(
        "src.kb_editor.validation.uuid4", lambda: SimpleNamespace(hex=next(hexes) * 4)
    )
    save_proposal(deps, ctx(), "why", [create()], creating=True)
    assert deps.proposals.get("CHG-1").items[0].article_id == "kb-cccccccc"  # type: ignore[union-attr]


def test_update_and_delete_require_article_id(deps: EditorDeps) -> None:
    for kind in (ChangeType.UPDATE, ChangeType.DELETE):
        item = ArticleChangeInput(change_type=kind, body="x")
        with pytest.raises(ProposalValidationError, match="needs article_id"):
            save_proposal(deps, ctx(), "why", [item], creating=True)


def test_create_requires_title_category_body(deps: EditorDeps) -> None:
    item = ArticleChangeInput(change_type=ChangeType.CREATE, title="T")
    with pytest.raises(ProposalValidationError, match="needs"):
        save_proposal(deps, ctx(), "why", [item], creating=True)


def test_delete_requires_live_article(deps: EditorDeps) -> None:
    gone = ArticleChangeInput(article_id="kb-009", change_type=ChangeType.DELETE)
    with pytest.raises(ProposalValidationError, match="not a live article"):
        save_proposal(deps, ctx(), "why", [gone], creating=True)
    stale = ArticleChangeInput(article_id="kb-001", change_type=ChangeType.DELETE, root_version=1)
    with pytest.raises(ProposalValidationError, match="not the live version"):
        save_proposal(deps, ctx(), "why", [stale], creating=True)
    live = ArticleChangeInput(article_id="kb-001", change_type=ChangeType.DELETE, root_version=2)
    save_proposal(deps, ctx(), "why", [live], creating=True)
    item = deps.proposals.get("CHG-1").items[0]  # type: ignore[union-attr]
    assert item.new_article is None and item.root_version == 2


def test_duplicate_article_ids_are_refused(deps: EditorDeps) -> None:
    with pytest.raises(ProposalValidationError, match="only once"):
        save_proposal(deps, ctx(), "why", [update(), update()], creating=True)


def test_propose_fails_when_proposal_exists_and_update_fails_when_missing(deps: EditorDeps) -> None:
    with pytest.raises(ProposalValidationError, match="no proposal exists"):
        save_proposal(deps, ctx(), "why", [update()], creating=False)
    save_proposal(deps, ctx(), "why", [update()], creating=True)
    with pytest.raises(ProposalValidationError, match="already exists"):
        save_proposal(deps, ctx(), "why", [update()], creating=True)


def test_update_proposal_resets_status_conflict_and_sets_trigger(deps: EditorDeps) -> None:
    save_proposal(deps, ctx(Trigger.AUTO), "why", [update()], creating=True)
    deps.proposals.set_status("CHG-1", ProposalStatus.REJECTED)
    deps.proposals.set_conflict("CHG-1", True)
    save_proposal(deps, ctx(Trigger.ARTICLE_UPDATE), "again", [update(body="v3")], creating=False)
    saved: Proposal = deps.proposals.get("CHG-1")  # type: ignore[assignment]
    assert saved.status == ProposalStatus.OPEN and saved.conflict is False
    assert saved.trigger == Trigger.ARTICLE_UPDATE and saved.rationale == "again"


def test_read_article_returns_json_with_version(deps: EditorDeps) -> None:
    assert '"version": 2' in read_article(deps, "kb-001", None)


def test_long_article_is_read_in_parts(deps: EditorDeps, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config.agents, "read_limit_chars", 4)
    deps.kb.get_article("kb-001").body = "abcdefgh"  # type: ignore[union-attr]
    first = read_article(deps, "kb-001", None)
    assert '"body": "abcd"' in first and "version=2 and offset=4" in first
    last = read_article(deps, "kb-001", 2, offset=4)
    assert '"body": "efgh"' in last and "cut at" not in last


@pytest.mark.parametrize(("article_id", "version"), [("kb-001", 1), ("kb-404", None)])
def test_read_article_refuses_an_unknown_article(
    deps: EditorDeps, article_id: str, version: int | None
) -> None:
    with pytest.raises(ProposalValidationError, match="not found"):
        read_article(deps, article_id, version)


def test_write_feedback_appends_to_memory(deps: EditorDeps) -> None:
    write_feedback(deps.memory, "Keep answers short")
    assert deps.memory.added == ["Keep answers short"]  # type: ignore[attr-defined]


def test_approved_proposal_cannot_be_updated_or_recreated(deps: EditorDeps) -> None:
    save_proposal(deps, ctx(), "why", [update()], creating=True)
    deps.proposals.set_status("CHG-1", ProposalStatus.APPROVED)
    for creating in (False, True):
        with pytest.raises(ProposalValidationError, match="already approved"):
            save_proposal(deps, ctx(), "again", [update(body="v3")], creating=creating)
    saved: Proposal = deps.proposals.get("CHG-1")  # type: ignore[assignment]
    assert saved.status == ProposalStatus.APPROVED and saved.rationale == "why"


def test_guard_turns_approved_refusal_into_error_string(deps: EditorDeps) -> None:
    save_proposal(deps, ctx(), "why", [update()], creating=True)
    deps.proposals.set_status("CHG-1", ProposalStatus.APPROVED)
    action = partial(save_proposal, deps, ctx(), "again", [update()], False)
    message = guard_tool("update_proposal", action, REFUSALS)
    assert message.startswith("update_proposal rejected:") and "already approved" in message


def test_rejected_proposal_can_still_be_reopened(deps: EditorDeps) -> None:
    save_proposal(deps, ctx(), "why", [update()], creating=True)
    deps.proposals.set_status("CHG-1", ProposalStatus.REJECTED)
    save_proposal(deps, ctx(), "again", [update(body="v3")], creating=False)
    saved: Proposal = deps.proposals.get("CHG-1")  # type: ignore[assignment]
    assert saved.status == ProposalStatus.OPEN


def manual(change_id: str = "MAN-001") -> ProductChange:
    return ProductChange(
        change_id=change_id,
        source=ChangeSource.MANUAL,
        published_at="2026-12-11",
        description="",
    )


def test_update_change_details_updates_manual_change_and_keeps_code_fields(
    deps: EditorDeps,
) -> None:
    deps.changes.upsert(manual())
    result = save_change_details(
        deps, EditorContext("MAN-001", Trigger.MANUAL), "T", "new_feature", ["Pro"], "Desc"
    )
    saved = deps.changes.get("MAN-001")
    assert "saved" in result and saved is not None
    assert (saved.title, saved.change_type, saved.plans_affected, saved.description) == (
        "T",
        "new_feature",
        ["Pro"],
        "Desc",
    )
    assert saved.source == ChangeSource.MANUAL and saved.published_at == "2026-12-11"


def test_update_change_details_refuses_auto_change(deps: EditorDeps) -> None:
    auto = manual("CHG-9").model_copy(update={"source": ChangeSource.AUTO, "description": "orig"})
    deps.changes.upsert(auto)
    action = partial(
        save_change_details, deps, EditorContext("CHG-9", Trigger.MANUAL), "T", "update", [], "X"
    )
    assert "read-only" in guard_tool("update_change_details", action, REFUSALS)
    assert deps.changes.get("CHG-9") == auto


def test_update_change_details_refuses_unknown_change(deps: EditorDeps) -> None:
    action = partial(
        save_change_details, deps, EditorContext("MAN-404", Trigger.MANUAL), "T", "update", [], "X"
    )
    assert "not found" in guard_tool("update_change_details", action, REFUSALS)


def test_tools_never_expose_change_id_or_code_set_values(deps: EditorDeps) -> None:
    forbidden = {"change_id", "trigger", "url", "updated_at", "source", "published_at"}
    for tool in build_editor_tools(deps):
        assert forbidden.isdisjoint(tool.args), tool.name
    details = next(t for t in build_editor_tools(deps) if t.name == "update_change_details")
    assert set(details.args) == {"title", "change_type", "plans_affected", "description"}
    create_schema = ArticleChangeInput.model_json_schema()["properties"]
    assert forbidden.isdisjoint(create_schema)


def test_update_change_details_renames_thread_to_title(deps: EditorDeps) -> None:
    deps.changes.upsert(manual())
    deps.threads.ensure("MAN-001", ThreadKind.EDITOR, "MAN-001")
    save_change_details(
        deps, EditorContext("MAN-001", Trigger.MANUAL), "Dark mode", "new_feature", [], "D"
    )
    assert deps.threads.get("MAN-001").title == "Dark mode"  # type: ignore[union-attr]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
