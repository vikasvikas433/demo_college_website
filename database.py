import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

from sqlalchemy import Integer, String, Text, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "demo.db"
BACKUP_DIR = DATA_DIR / "backups"


def get_database_url(db_url: str | None = None) -> str:
    url = db_url or os.getenv("DATABASE_URL")
    if url:
        return url
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"


class Base(DeclarativeBase):
    pass


class AdmissionInquiry(Base):
    """SQLite table for admissions prospectus & counseling inquiries."""

    __tablename__ = "admission_inquiries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    program: Mapped[str] = mapped_column(String(40), nullable=False)
    qualifications: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="new",
        server_default=text("'new'"),
    )
    created_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("(datetime('now'))"),
    )


class ContactMessage(Base):
    """SQLite table for general contact page messages."""

    __tablename__ = "contact_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False)
    topic: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="new",
        server_default=text("'new'"),
    )
    created_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        server_default=text("(datetime('now'))"),
    )


def create_db_engine(db_url: str | None = None):
    url = get_database_url(db_url)
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    eng = create_engine(url, connect_args=connect_args)

    if is_sqlite:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.close()

    return eng


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def _ensure_status_column(target_engine, table_name: str) -> None:
    if not str(target_engine.url).startswith("sqlite"):
        return
    with target_engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        }
        if "status" not in cols:
            conn.execute(
                text(f"ALTER TABLE {table_name} ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'new'")
            )


def init_db(target_engine=engine) -> None:
    Base.metadata.create_all(bind=target_engine)
    _ensure_status_column(target_engine, "admission_inquiries")
    _ensure_status_column(target_engine, "contact_messages")


def backup_database(
    source_db_path: Path = DEFAULT_DB_PATH,
    backup_dir: Path = BACKUP_DIR,
) -> Path:
    """Create a hot-consistent SQLite backup copy in backup_dir."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    dest_path = backup_dir / f"demo_backup_{timestamp}.db"

    with sqlite3.connect(source_db_path) as src_conn:
        with sqlite3.connect(dest_path) as dst_conn:
            src_conn.backup(dst_conn)

    return dest_path


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
