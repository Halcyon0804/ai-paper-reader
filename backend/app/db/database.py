from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


def _ensure_sqlite_directory(database_url: str) -> None:
    prefix = "sqlite:///"
    if database_url.startswith(prefix) and not database_url.endswith(":memory:"):
        database_path = Path(database_url.removeprefix(prefix))
        database_path.parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_directory(settings.resolved_database_url)
engine = create_engine(settings.resolved_database_url)


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    if settings.resolved_database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def initialize_database() -> None:
    from app.db import models  # noqa: F401

    settings.paper_storage_path.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _apply_sqlite_column_migrations()


#: Columns added after a table already existed. ``create_all`` only creates
#: missing tables, so an existing database needs an explicit ALTER TABLE.
_SQLITE_ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    (
        "notes",
        "color",
        "ALTER TABLE notes ADD COLUMN color VARCHAR(16) NOT NULL DEFAULT 'amber'",
    ),
    (
        "notes",
        "quote",
        "ALTER TABLE notes ADD COLUMN quote TEXT",
    ),
    (
        "notes",
        "pinned",
        "ALTER TABLE notes ADD COLUMN pinned BOOLEAN NOT NULL DEFAULT 0",
    ),
)


def _apply_sqlite_column_migrations() -> None:
    if not settings.resolved_database_url.startswith("sqlite"):
        return
    with engine.begin() as connection:
        for table, column, statement in _SQLITE_ADDED_COLUMNS:
            existing = {
                row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")
            }
            # An empty result means the table is absent; create_all will handle it.
            if not existing or column in existing:
                continue
            connection.exec_driver_sql(statement)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session

