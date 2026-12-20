import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from database import (
    DEFAULT_DB_PATH,
    AdmissionInquiry,
    ContactMessage,
    SessionLocal,
    backup_database,
    get_db,
    init_db,
)
from exports import (
    EXPORT_CONFIGS,
    build_csv_content,
    query_dataset_records,
    sync_all_csv_exports,
    sync_csv_export,
)
from schemas import (
    AdmissionCreate,
    AdmissionRecord,
    ContactCreate,
    ContactRecord,
    StatusUpdate,
)

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_HTML_PAGES = {
    "index.html",
    "about.html",
    "departments.html",
    "admissions.html",
    "contact.html",
}

security = HTTPBasic(auto_error=True)

RESOURCE_SCHEMAS = {
    "admissions": AdmissionRecord,
    "contact": ContactRecord,
}


def verify_admin(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    expected_user = os.getenv("ADMIN_USERNAME", "admin")
    expected_pass = os.getenv("ADMIN_PASSWORD", "demo@2026")
    user_ok = secrets.compare_digest(credentials.username.encode("utf-8"), expected_user.encode("utf-8"))
    pass_ok = secrets.compare_digest(credentials.password.encode("utf-8"), expected_pass.encode("utf-8"))

    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin credentials.",
            headers={"WWW-Authenticate": 'Basic realm="Demo Admin"'},
        )
    return credentials.username


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as db:
        sync_all_csv_exports(db)
    yield


app = FastAPI(
    title="Demo Website API",
    description="FastAPI + SQLite backend for Demo Admissions Inquiry and Contact forms",
    version="1.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    field_errors: dict[str, str] = {}
    for err in exc.errors():
        loc = err.get("loc", ())
        field_name = str(loc[-1]) if loc else "form"
        msg = err.get("msg", "Invalid value.")
        if msg.startswith("Value error, "):
            msg = msg.removeprefix("Value error, ")
        if field_name == "program":
            msg = "Please select a valid program."
        elif field_name == "topic":
            msg = "Please select a valid department or topic."
        field_errors[field_name] = msg

    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "success": False,
            "message": "Please correct the highlighted fields and try again.",
            "errors": field_errors,
        },
    )


@app.get("/api/health")
def health_check():
    return {"success": True, "status": "ok"}


@app.post("/api/admissions", status_code=status.HTTP_201_CREATED)
def create_admission(payload: AdmissionCreate, db: Session = Depends(get_db)):
    record = AdmissionInquiry(
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        program=payload.program,
        qualifications=payload.qualifications,
        message=payload.message,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    sync_csv_export(db, "admissions")

    return {
        "success": True,
        "message": f"Admission inquiry #{record.id} submitted and stored successfully.",
        "record": AdmissionRecord.model_validate(record).model_dump(),
    }


@app.post("/api/contact", status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, db: Session = Depends(get_db)):
    record = ContactMessage(
        name=payload.name,
        email=payload.email,
        topic=payload.topic,
        message=payload.message,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    sync_csv_export(db, "contact")

    return {
        "success": True,
        "message": f"Message #{record.id} received and stored successfully.",
        "record": ContactRecord.model_validate(record).model_dump(),
    }


@app.get("/api/admissions")
def list_admissions(
    q: str = Query(default="", max_length=100),
    record_status: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    rows = query_dataset_records(db, "admissions", search=q, record_status=record_status)
    records = [AdmissionRecord.model_validate(row).model_dump() for row in rows]
    return {"success": True, "count": len(records), "records": records}


@app.get("/api/contact")
def list_contacts(
    q: str = Query(default="", max_length=100),
    record_status: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    rows = query_dataset_records(db, "contact", search=q, record_status=record_status)
    records = [ContactRecord.model_validate(row).model_dump() for row in rows]
    return {"success": True, "count": len(records), "records": records}


def _update_record_status(resource_key: str, record_id: int, payload: StatusUpdate, db: Session):
    cfg = EXPORT_CONFIGS[resource_key]
    schema = RESOURCE_SCHEMAS[resource_key]
    record = db.get(cfg["model"], record_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"{cfg['label']} #{record_id} not found.")
    record.status = payload.status
    db.commit()
    db.refresh(record)
    sync_csv_export(db, resource_key)
    return {
        "success": True,
        "message": f"{cfg['label']} #{record.id} marked as {record.status}.",
        "record": schema.model_validate(record).model_dump(),
    }


def _delete_record(resource_key: str, record_id: int, db: Session):
    cfg = EXPORT_CONFIGS[resource_key]
    record = db.get(cfg["model"], record_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"{cfg['label']} #{record_id} not found.")
    db.delete(record)
    db.commit()
    sync_csv_export(db, resource_key)
    return {"success": True, "message": f"{cfg['label']} #{record_id} deleted."}


@app.patch("/api/admissions/{record_id}")
def update_admission_status(
    record_id: int,
    payload: StatusUpdate,
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    return _update_record_status("admissions", record_id, payload, db)


@app.patch("/api/contact/{record_id}")
def update_contact_status(
    record_id: int,
    payload: StatusUpdate,
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    return _update_record_status("contact", record_id, payload, db)


@app.delete("/api/admissions/{record_id}")
def delete_admission(
    record_id: int,
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    return _delete_record("admissions", record_id, db)


@app.delete("/api/contact/{record_id}")
def delete_contact(
    record_id: int,
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    return _delete_record("contact", record_id, db)


@app.get("/api/export/{dataset}.csv")
def export_csv(
    dataset: str,
    q: str = Query(default="", max_length=100),
    record_status: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    _admin: str = Depends(verify_admin),
):
    if dataset not in EXPORT_CONFIGS:
        raise HTTPException(status_code=404, detail="Unknown export dataset.")

    rows = query_dataset_records(db, dataset, search=q, record_status=record_status)
    csv_text = "\ufeff" + build_csv_content(rows, dataset)

    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="demo_{dataset}.csv"'},
    )


@app.post("/api/backup")
def create_backup(_admin: str = Depends(verify_admin)):
    if not DEFAULT_DB_PATH.exists():
        init_db()
    backup_path = backup_database()
    return {
        "success": True,
        "message": f"Database backup saved to data/backups/{backup_path.name}.",
        "filename": backup_path.name,
    }


app.mount("/css", StaticFiles(directory=str(BASE_DIR / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(BASE_DIR / "js")), name="js")
app.mount("/assets", StaticFiles(directory=str(BASE_DIR / "assets")), name="assets")


@app.get("/", include_in_schema=False)
def serve_home():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/submissions.html", include_in_schema=False)
def serve_submissions(_admin: str = Depends(verify_admin)):
    return FileResponse(BASE_DIR / "submissions.html")


@app.get("/{page_name}", include_in_schema=False)
def serve_html_page(page_name: str):
    if page_name not in PUBLIC_HTML_PAGES:
        raise HTTPException(status_code=404, detail="Not Found")
    return FileResponse(BASE_DIR / page_name)


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host=host, port=port, reload=False)
