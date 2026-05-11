import os
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

load_dotenv()

API_KEY = os.getenv("API_KEY", "changeme")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads"))
VERSION_FILE = Path("version.json")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB

UPLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(title="APK Update Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _read_store() -> dict:
    if not VERSION_FILE.exists():
        return {"versions": []}
    return json.loads(VERSION_FILE.read_text())


def _write_store(data: dict):
    VERSION_FILE.write_text(json.dumps(data, indent=2))


def _require_api_key(x_api_key: Optional[str]):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.get("/api/version")
def get_latest_version(request: Request):
    store = _read_store()
    if not store["versions"]:
        raise HTTPException(status_code=404, detail="No APK uploaded yet")
    latest = store["versions"][-1]
    base_url = str(request.base_url).rstrip("/")
    return {
        "version": latest["version"],
        "download_url": f"{base_url}/api/download/latest",
        "size_bytes": latest["size_bytes"],
        "uploaded_at": latest["uploaded_at"],
    }


@app.post("/api/upload")
async def upload_apk(
    version: str = Form(...),
    apk: UploadFile = File(...),
    x_api_key: Optional[str] = Header(None),
):
    _require_api_key(x_api_key)

    if not apk.filename or not apk.filename.lower().endswith(".apk"):
        raise HTTPException(status_code=400, detail="File must be an .apk")

    safe_version = version.strip().replace("/", "_").replace("..", "_")
    filename = f"{safe_version}_{apk.filename}"
    dest = UPLOAD_DIR / filename

    size = 0
    with dest.open("wb") as f:
        while chunk := await apk.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="APK exceeds 50 MB limit")
            f.write(chunk)

    uploaded_at = datetime.now(timezone.utc).isoformat()
    store = _read_store()
    store["versions"].append({
        "version": safe_version,
        "filename": filename,
        "size_bytes": size,
        "uploaded_at": uploaded_at,
    })
    _write_store(store)

    return {"status": "ok", "version": safe_version, "size_bytes": size}


@app.get("/api/download/latest")
def download_latest():
    store = _read_store()
    if not store["versions"]:
        raise HTTPException(status_code=404, detail="No APK uploaded yet")
    latest = store["versions"][-1]
    filepath = UPLOAD_DIR / latest["filename"]
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="APK file missing on disk")
    return FileResponse(
        path=str(filepath),
        filename=latest["filename"],
        media_type="application/vnd.android.package-archive",
    )


@app.get("/api/versions")
def list_versions():
    return _read_store()["versions"]
