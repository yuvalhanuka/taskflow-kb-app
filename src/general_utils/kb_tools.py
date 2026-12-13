"""The kb_query tool shared by the support assistant and the KB editor."""

from functools import partial

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from services.gaps.gap_service import GapService
from services.kb.search_service import SearchService
from src.general_utils.guard import guard_tool
from src.schemas.gap import Gap
from src.schemas.search import Chunk

KNOWN_GAPS_TITLE = "KNOWN ACTIVE GAPS (already reported; open questions, not facts):"


class KbQueryInput(BaseModel):
    """Input of the kb_query tool."""

    query: str = Field(min_length=1, description="Natural-language search query.")


def format_search_results(chunks: list[Chunk]) -> str:
    """Render search results as labelled blocks."""
    blocks = [
        f"[{chunk.article_id}] title: {chunk.title} | url: {chunk.url} | "
        f"updated_at: {chunk.updated_at}\n{chunk.text}"
        for chunk in chunks
    ]
    return "\n\n---\n\n".join(blocks)


def format_known_gaps(gaps: list[Gap]) -> str:
    """Render the active gaps of the found articles, or an empty string if there are none."""
    if not gaps:
        return ""
    lines = [f"- {gap.gap_id} ({', '.join(gap.article_ids)}): {gap.description}" for gap in gaps]
    return "\n\n===\n\n" + "\n".join([KNOWN_GAPS_TITLE, *lines])


def run_kb_query(search: SearchService, gaps: GapService, query: str) -> str:
    """Search the KB and format the hits, followed by the known gaps of the found articles."""
    chunks = search.query(query)
    if not chunks:
        return "No results found in the KB for this query."
    known = gaps.active_for({chunk.article_id for chunk in chunks})
    return format_search_results(chunks) + format_known_gaps(known)


def build_kb_query_tool(search: SearchService, gaps: GapService) -> BaseTool:
    """Create the kb_query tool, shared by both agents."""

    @tool(args_schema=KbQueryInput)
    def kb_query(query: str) -> str:
        """Search the knowledge base for help-center article passages.

        Use this first for any question about TaskFlow and to find articles affected by a
        change. Returns labelled blocks with article id, title, url, updated_at and text, and
        then the known active gaps of those articles, if any. Run several distinct queries when
        the first does not cover the topic.
        """
        return guard_tool("kb_query", partial(run_kb_query, search, gaps, query))

    return kb_query
