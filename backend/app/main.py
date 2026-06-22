from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .analyzer import EXT_BY_LANG, detect_language, analyze_code
from .artifacts import generate_fixed_code, generate_report, generate_tests

DB_PATH = Path(__file__).resolve().parent.parent / "reviewcodeai.db"
MAX_SIZE = 350_000
ALLOWED_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".html", ".htm", ".css", ".json", ".txt", ""}

app = FastAPI(title="ReviewCodeAI Stable", version="13.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT NOT NULL,
                original_file_name TEXT NOT NULL,
                recommended_file_name TEXT NOT NULL,
                language TEXT NOT NULL,
                health_score INTEGER NOT NULL,
                original_code TEXT NOT NULL,
                fixed_code TEXT NOT NULL,
                test_code TEXT NOT NULL,
                report_markdown TEXT NOT NULL,
                review_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


init_db()


def safe_filename(name: str | None) -> str:
    raw = (name or "reviewed-code").strip() or "reviewed-code"
    raw = Path(raw).name
    raw = re.sub(r"[^A-Za-z0-9_.-]+", "-", raw).strip(".-")
    return raw or "reviewed-code"


def row_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "project_name": row["project_name"],
        "file_name": row["original_file_name"],
        "recommended_file_name": row["recommended_file_name"],
        "language": row["language"],
        "health_score": row["health_score"],
        "original_code": row["original_code"],
        "fixed_code": row["fixed_code"],
        "test_code": row["test_code"],
        "report_markdown": row["report_markdown"],
        "review": json.loads(row["review_json"]),
        "created_at": row["created_at"],
    }


def get_row(review_id: int) -> sqlite3.Row | None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()


class PasteRequest(BaseModel):
    project_name: str = "Code Review"
    file_name: str = "reviewed-code"
    code: str
    language_preference: str = "auto"


class AskRequest(BaseModel):
    question: str


async def create_review(project_name: str, file_name: str, code: str, language_preference: str = "auto") -> dict:
    if not code or not code.strip():
        raise HTTPException(status_code=400, detail="Paste or upload code before reviewing.")

    original_name = safe_filename(file_name)
    meta = detect_language(original_name, code, language_preference)
    clean_code = meta["clean_code"]
    language = meta["language"]

    review = analyze_code(language, clean_code, meta)
    fixed_code = generate_fixed_code(language, clean_code, review)
    test_code = generate_tests(language, meta["recommended_file_name"], clean_code, review)
    report = generate_report(project_name, original_name, review)

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute(
            """
            INSERT INTO reviews (
                project_name, original_file_name, recommended_file_name, language, health_score,
                original_code, fixed_code, test_code, report_markdown, review_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_name or "Code Review",
                original_name,
                meta["recommended_file_name"],
                language,
                review["score"],
                clean_code,
                fixed_code,
                test_code,
                report,
                json.dumps(review),
            ),
        )
        conn.commit()
        new_id = int(cursor.lastrowid)

    row = get_row(new_id)
    assert row is not None
    return row_to_dict(row)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "name": "ReviewCodeAI", "version": "13.0"}


@app.post("/api/review/paste")
async def review_paste(payload: PasteRequest):
    return await create_review(payload.project_name, payload.file_name, payload.code, payload.language_preference)


@app.post("/api/review/upload")
async def review_upload(
    project_name: str = Form("Code Review"),
    language_preference: str = Form("auto"),
    file: UploadFile = File(...),
):
    name = safe_filename(file.filename or "uploaded-code")
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {suffix}")
    raw = await file.read()
    if len(raw) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="File too large. Keep it under 350 KB.")
    try:
        code = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Only UTF-8 text files are supported.")
    return await create_review(project_name, name, code, language_preference)


@app.get("/api/reviews")
def list_reviews():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, project_name, original_file_name AS file_name, recommended_file_name, language, health_score, created_at FROM reviews ORDER BY id DESC LIMIT 30"
        ).fetchall()
    return [dict(row) for row in rows]


@app.delete("/api/reviews")
def clear_reviews():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM reviews")
        conn.commit()
    return {"ok": True}


@app.get("/api/reviews/{review_id}")
def get_review(review_id: int):
    row = get_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="Review not found")
    return row_to_dict(row)


@app.post("/api/reviews/{review_id}/ask")
def ask(review_id: int, payload: AskRequest):
    row = get_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="Review not found")
    review = json.loads(row["review_json"])
    question = (payload.question or "").lower().strip()
    if not question:
        return {"answer": "Ask about score, language detection, first issue, fixed code, tests, or download file name."}
    if "language" in question or "file" in question or "name" in question:
        answer = f"This was reviewed as {row['language']}. Recommended download name: {row['recommended_file_name']}. {review.get('language_note') or 'No file/content mismatch was detected.'}"
    elif "score" in question:
        metrics = review.get("metrics", {})
        answer = f"The score is {row['health_score']}/100 because the analyzer found {metrics.get('issue_count', 0)} issue(s): {metrics.get('high', 0)} high, {metrics.get('medium', 0)} medium, and {metrics.get('low', 0)} low."
    elif "fix" in question or "fixed" in question:
        answer = f"Open the Fixed code tab or download {Path(row['recommended_file_name']).stem}-fixed{review.get('extension', '.txt')}. The fixed draft is generated for {row['language']}."
    elif review.get("issues"):
        first = review["issues"][0]
        answer = f"Start with {first.get('title')} on line {first.get('line')} ({first.get('severity')}). Fix: {first.get('suggestion')}"
    else:
        answer = "No blocking issue was found for this exact code. Add tests and run your language-specific linter before pushing."
    return {"answer": answer}


@app.get("/api/reviews/{review_id}/download/{artifact}")
def download(review_id: int, artifact: str):
    row = get_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="Review not found")
    review = json.loads(row["review_json"])
    recommended = row["recommended_file_name"] or "reviewed-code.txt"
    stem = Path(recommended).stem or f"review-{review_id}"
    ext = review.get("extension") or EXT_BY_LANG.get(row["language"], ".txt")
    if artifact == "fixed":
        filename = f"{stem}-fixed{ext}"
        return PlainTextResponse(row["fixed_code"], headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    if artifact == "tests":
        lang = row["language"]
        if lang in {"javascript", "typescript", "react", "react-typescript"}:
            filename = f"{stem}.test.js"
        elif lang == "python":
            filename = f"test_{stem}.py"
        elif lang == "java":
            filename = f"{stem}Test.java"
        elif lang == "css":
            filename = f"{stem}-css-checklist.txt"
        else:
            filename = f"{stem}-tests.txt"
        return PlainTextResponse(row["test_code"], headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    if artifact == "report":
        filename = f"{stem}-report.md"
        return PlainTextResponse(row["report_markdown"], headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    raise HTTPException(status_code=400, detail="Unknown artifact")
