"""Entry point used by the packaged Windows build.

The packaged app runs the API and the built web app from a single process so the
distributed folder needs only one port and no separate web server.
"""

import sys

import uvicorn

from app.config import settings
from app.main import app


def main() -> int:
    uvicorn.run(
        app,
        host=settings.app_host,
        port=settings.app_port,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
