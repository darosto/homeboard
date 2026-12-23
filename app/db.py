"""Datenbank-Setup (SQLite via SQLModel)."""

import os
from collections.abc import Generator

from sqlmodel import Session, SQLModel, create_engine

DATABASE_URL = os.environ.get("HOMEBOARD_DATABASE_URL", "sqlite:///data/homeboard.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, echo=False)


def init_db() -> None:
    import app.models  # noqa: F401  (Modelle registrieren)

    # SQLite-Dateiverzeichnis anlegen, falls nicht vorhanden
    if DATABASE_URL.startswith("sqlite"):
        db_path = DATABASE_URL.removeprefix("sqlite:///")
        parent = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(parent, exist_ok=True)

    SQLModel.metadata.create_all(engine)
    _migrate_sqlite()


def _migrate_sqlite() -> None:
    """Leichtgewichtige Migration: fehlende Spalten ergänzen (kein Alembic).

    ``create_all`` ergänzt keine Spalten in bestehenden Tabellen – ohne
    das müsste bei Schemaänderungen das ganze Volume gelöscht werden.
    """
    if not DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        existing = {row[1] for row in conn.execute(text("PRAGMA table_info(link)"))}
        if not existing:  # Tabelle gibt es noch nicht (wird von create_all angelegt)
            return
        if "icon" not in existing:
            conn.execute(text("ALTER TABLE link ADD COLUMN icon VARCHAR NOT NULL DEFAULT ''"))


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
