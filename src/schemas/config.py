"""Application configuration schema and module-level singleton."""

import os
from pathlib import Path
from typing import Annotated, Any

import yaml
from dotenv import load_dotenv
from pydantic import AfterValidator, BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config.yaml"


def _resolve_from_root(path: Path) -> Path:
    """Resolve relative paths against the project root, not the working directory."""
    return path if path.is_absolute() else PROJECT_ROOT / path


RootPath = Annotated[Path, AfterValidator(_resolve_from_root)]


class ModelsConfig(BaseModel):
    """LLM and embedding model names."""

    provider: str
    use_responses_api: bool
    support_assistant: str
    kb_editor: str
    utility: str
    judge: str
    embedding: str


class RetrievalConfig(BaseModel):
    """Chunking and hybrid-search parameters."""

    chunk_size: int = Field(gt=0)
    chunk_overlap: int = Field(ge=0)
    k: int = Field(gt=0)


class AgentsConfig(BaseModel):
    """Agent runtime parameters."""

    recursion_limit: int = Field(ge=10, le=5000)
    summarization_trigger_tokens: int = Field(gt=0)
    read_limit_chars: int = Field(gt=0)


class FeedbackConfig(BaseModel):
    """Feedback memory parameters."""

    summarize_threshold_tokens: int = Field(gt=0)


class FeedConfig(BaseModel):
    """Scheduled changelog feed parameters."""

    interval_hours: float = Field(gt=0)
    startup_delay_seconds: float = Field(ge=0)
    changelog_url: str


class ApiConfig(BaseModel):
    """FastAPI server parameters."""

    host: str
    port: int


class PathsConfig(BaseModel):
    """Filesystem locations for seed and runtime data.

    The agents' chat memory (`checkpoints`) has its own file: in one shared file, its connection
    and the app's would block each other while waiting for the write lock.
    """

    seed_articles: RootPath
    seed_changes: RootPath
    chroma_dir: RootPath
    sqlite: RootPath
    checkpoints: RootPath


class EvalsConfig(BaseModel):
    """Evaluation datasets, reports and run parameters."""

    k_values: list[Annotated[int, Field(gt=0)]] = Field(min_length=1)
    meta_rounds: int = Field(ge=2)
    max_concurrency: int = Field(gt=0)
    test_articles: RootPath
    retrieval_dataset: RootPath
    assistant_dataset: RootPath
    meta_dataset: RootPath
    reports_dir: RootPath


class AppConfig(BaseModel):
    """Root application configuration."""

    models: ModelsConfig
    retrieval: RetrievalConfig
    agents: AgentsConfig
    feedback: FeedbackConfig
    feed: FeedConfig
    api: ApiConfig
    paths: PathsConfig
    evals: EvalsConfig


def _apply_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    """Let Docker bind the server to every interface through `API_HOST`."""
    if host := os.environ.get("API_HOST"):
        raw["api"]["host"] = host
    return raw


def _load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """Load environment variables and parse config.yaml."""
    load_dotenv()
    with path.open(encoding="utf-8") as file:
        return AppConfig.model_validate(_apply_env_overrides(yaml.safe_load(file)))


config = _load_config()
