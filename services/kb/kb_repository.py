"""SQLite persistence of article versions and KB versions."""

import json
import logging
from sqlite3 import Connection, Row

from services.shared.sqlite import SqliteDb
from services.shared.time_utils import utc_now_iso
from src.schemas import Article, ArticleVersion, KbVersion

logger = logging.getLogger(__name__)

_TABLES = (
    """CREATE TABLE IF NOT EXISTS articles (
        article_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        title TEXT NOT NULL,
        category TEXT NOT NULL,
        tags TEXT NOT NULL,
        url TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        body TEXT NOT NULL,
        PRIMARY KEY (article_id, version)
    )""",
    """CREATE TABLE IF NOT EXISTS kb_versions (
        kb_version INTEGER PRIMARY KEY,
        updated_at TEXT NOT NULL,
        source TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS kb_version_changes (
        kb_version INTEGER NOT NULL,
        article_id TEXT NOT NULL,
        article_version INTEGER,
        PRIMARY KEY (kb_version, article_id)
    )""",
)
_LIVE_ARTICLES = """
    SELECT article_id, article_version FROM (
        SELECT article_id, article_version, MAX(kb_version)
        FROM kb_version_changes WHERE kb_version <= ? GROUP BY article_id
    ) WHERE article_version IS NOT NULL ORDER BY article_id
"""
_ARTICLE_HISTORY = """
    SELECT article_version AS version, kb_version, source, updated_at
    FROM kb_version_changes JOIN kb_versions USING (kb_version)
    WHERE article_id = ? AND article_version IS NOT NULL ORDER BY article_version
"""


class KbRepository:
    """Stores every article version, and what each KB version changed.

    A KB version keeps only its changed articles (an empty article version means deleted),
    so the live KB is the latest change of every article.
    """

    def __init__(self, db: SqliteDb) -> None:
        """Create the tables if they are missing."""
        self._db = db
        for table in _TABLES:
            db.write(table)

    def commit(self, articles: list[Article], deleted_ids: list[str], source: str) -> KbVersion:
        """Save new article versions and deletions as one KB version, all or nothing.

        Args:
            source: What caused the version: the seed, a manual edit or a change id.
        """
        changed: dict[str, int | None] = {article.id: article.version for article in articles}
        changed |= dict.fromkeys(deleted_ids)
        with self._db.transaction() as connection:
            number = _insert_kb_version(connection, source)
            connection.executemany(
                "INSERT INTO articles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", map(_to_row, articles)
            )
            connection.executemany(
                "INSERT INTO kb_version_changes VALUES (?, ?, ?)",
                [(number, article_id, version) for article_id, version in changed.items()],
            )
        logger.info("Committed KB version %d from %s", number, source)
        return self.get_kb(number)

    def get_kb(self, kb_version: int) -> KbVersion:
        """Rebuild one KB version from the change rows.

        Raises:
            KeyError: If that KB version does not exist.
        """
        row = self._db.query_one("SELECT * FROM kb_versions WHERE kb_version = ?", (kb_version,))
        if row is None:
            raise KeyError(f"KB version {kb_version}")
        live = self._db.query_all(_LIVE_ARTICLES, (kb_version,))
        articles = {item["article_id"]: item["article_version"] for item in live}
        return KbVersion(**dict(row), articles=articles)

    def latest_kb(self) -> KbVersion | None:
        """Return the live KB version, or None before the seed was loaded."""
        row = self._db.query_one("SELECT MAX(kb_version) AS latest FROM kb_versions")
        return self.get_kb(row["latest"]) if row and row["latest"] else None

    def get_article(self, article_id: str, version: int) -> Article | None:
        """Load one article version, or None if it does not exist."""
        row = self._db.query_one(
            "SELECT * FROM articles WHERE article_id = ? AND version = ?", (article_id, version)
        )
        return _to_article(row) if row else None

    def article_history(self, article_id: str) -> list[ArticleVersion]:
        """List every version of an article, oldest first, with what caused it."""
        rows = self._db.query_all(_ARTICLE_HISTORY, (article_id,))
        return [ArticleVersion(**dict(row)) for row in rows]


def _insert_kb_version(connection: Connection, source: str) -> int:
    """Add the next KB version and return its number."""
    cursor = connection.execute(
        "INSERT INTO kb_versions (updated_at, source) VALUES (?, ?)", (utc_now_iso(), source)
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def _to_row(article: Article) -> tuple[str | int, ...]:
    """Convert an article to a row of the articles table."""
    return (
        article.id,
        article.version,
        article.title,
        article.category,
        json.dumps(article.tags),
        article.url,
        article.updated_at,
        article.body,
    )


def _to_article(row: Row) -> Article:
    """Convert a row of the articles table to an article."""
    return Article(**{**dict(row), "id": row["article_id"], "tags": json.loads(row["tags"])})
