"""Entry point: run the Knowledge Brain API server."""

import uvicorn

from api.app import create_app
from src.general_utils.logging_setup import setup_logging
from src.schemas.config import config


def main() -> None:
    """Start the API server with host and port from config.yaml."""
    setup_logging()
    uvicorn.run(create_app(), host=config.api.host, port=config.api.port)


if __name__ == "__main__":
    main()
