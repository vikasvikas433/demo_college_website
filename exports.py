import csv
import io
import logging
import os
import tempfile
from pathlib import Path

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from database import DATA_DIR, AdmissionInquiry, ContactMessage

EXPORTS_DIR = DATA_DIR / "exports"
logger = logging.getLogger(__name__)

EXPORT_CONFIGS = {
    "admissions": {
        "model": AdmissionInquiry,
        "search_fields": ("full_name", "email", "phone", "program", "qualifications", "message"),
        "csv_headers": ["ID", "Full Name", "Email", "Phone", "Program", "Qualifications", "Message", "Status", "Created At"],
        "csv_attrs": ("id", "full_name", "email", "phone", "program", "qualifications", "message", "status", "created_at"),
        "label": "Admission inquiry",
    },
    "contact": {
        "model": ContactMessage,
        "search_fields": ("name", "email", "topic", "message"),
        "csv_headers": ["ID", "Name", "Email", "Topic", "Message", "Status", "Created At"],
        "csv_attrs": ("id", "name", "email", "topic", "message", "status", "created_at"),
        "label": "Contact message",
    },
}


def safe_csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def query_dataset_records(
    db: Session,
    dataset: str,
    search: str = "",
    record_status: str = "",
):
    cfg = EXPORT_CONFIGS[dataset]
    model = cfg["model"]
    stmt = select(model).order_by(desc(model.id))

    if record_status in ("new", "contacted", "resolved"):
        stmt = stmt.where(model.status == record_status)

    term = search.strip()
    if term:
        pattern = f"%{term}%"
        stmt = stmt.where(or_(*(getattr(model, col).ilike(pattern) for col in cfg["search_fields"])))

    return db.scalars(stmt).all()


def build_csv_content(rows, dataset: str) -> str:
    cfg = EXPORT_CONFIGS[dataset]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(cfg["csv_headers"])
    for row in rows:
        writer.writerow([safe_csv_cell(getattr(row, attr)) for attr in cfg["csv_attrs"]])
    return buffer.getvalue()


def resolve_exports_dir(export_dir: Path | None = None) -> Path:
    if export_dir is not None:
        return export_dir
    env_dir = os.getenv("EXPORTS_DIR")
    return Path(env_dir) if env_dir else EXPORTS_DIR


def sync_csv_export(
    db: Session,
    dataset: str,
    export_dir: Path | None = None,
) -> Path | None:
    """Write all rows of a dataset to an Excel-ready UTF-8-BOM CSV file."""
    target_dir = resolve_exports_dir(export_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / f"{dataset}.csv"

    rows = query_dataset_records(db, dataset)
    csv_text = build_csv_content(rows, dataset)

    tmp_path = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{dataset}_", suffix=".csv.tmp", dir=str(target_dir))
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
            f.write(csv_text)
        os.replace(tmp_path, target_file)
        return target_file
    except OSError as exc:
        # Never fail a form submission if Excel has the CSV locked open.
        logger.warning("Could not update %s (file may be open in Excel): %s", target_file, exc)
        if tmp_path and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return None


def sync_all_csv_exports(db: Session, export_dir: Path | None = None) -> None:
    for dataset in EXPORT_CONFIGS:
        sync_csv_export(db, dataset, export_dir=export_dir)
