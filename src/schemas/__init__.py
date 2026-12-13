"""Shared domain models."""

from src.schemas.article import Article, ArticleVersion, KbVersion
from src.schemas.gap import Gap, GapStatus
from src.schemas.preference import AgentName, Preference
from src.schemas.product_change import ChangeSource, ProductChange
from src.schemas.proposal import ArticleChange, ChangeType, Proposal, ProposalStatus, Trigger
from src.schemas.search import Chunk

__all__ = [
    "AgentName",
    "Article",
    "ArticleChange",
    "ArticleVersion",
    "ChangeSource",
    "ChangeType",
    "Chunk",
    "Gap",
    "GapStatus",
    "KbVersion",
    "Preference",
    "ProductChange",
    "Proposal",
    "ProposalStatus",
    "Trigger",
]
