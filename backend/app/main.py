import os
import re
import shutil
from pathlib import Path
from typing import List

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, pipeline, rag
from .config import (ALLOW_DIRECT_FALLBACK, BACKEND_URL, N8N_GENERATE_WEBHOOK,
                     N8N_STORE_WEBHOOK, UPLOAD_DIR)

app = FastAPI(title="Study Atelier")
db.init()

CODE_RE = re.compile(r"^[0-9a-f]{8}$")


def norm_code(code: str) -> str:
    return (code or "").strip().lower()


def need_code(jid: str, code: str):
    """The Chat Code (= study set id) authorises teacher actions on that study set only."""
    if not CODE_RE.fullmatch(jid or "") or norm_code(code) != jid:
        raise HTTPException(401, "Invalid Chat Code")


# ---------------- student side ----------------
@app.post("/api/jobs")
async def create_job(
    title: str = Form(...),
    num_questions: int = Form(8),
    difficulty: str = Form("medium"),
    files: List[UploadFile] = File(...),
):
    jid = db.create_job(title, num_questions, difficulty)
    total = 0
    for f in files:
        path = os.path.join(UPLOAD_DIR, f"{jid}_{f.filename}")
        with open(path, "wb") as out:
            shutil.copyfileobj(f.file, out)
        total += rag.ingest(jid, path, f.filename)
    if total == 0:
        raise HTTPException(400, "No readable text found in the uploaded files")
    db.log(jid, "RAG", f"Indexed {total} chunks from {len(files)} file(s)")
    return {"id": jid, "chunks": total}


@app.post("/api/jobs/{jid}/start")
async def start(jid: str, bg: BackgroundTasks):
    if not db.get_job(jid):
        raise HTTPException(404)
    db.update(jid, status="queued", stage="intake")
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(N8N_GENERATE_WEBHOOK, json={"job_id": jid, "backend": BACKEND_URL})
            r.raise_for_status()
        return {"via": "n8n"}
    except Exception:
        if not ALLOW_DIRECT_FALLBACK:
            raise HTTPException(502, "n8n webhook unreachable")
        db.log(jid, "System", "n8n unreachable — running directly")
        bg.add_task(pipeline.run, jid)
        return {"via": "direct"}


@app.post("/api/pipeline/run/{jid}")  # called BY n8n
def run_from_n8n(jid: str, bg: BackgroundTasks):
    if not db.get_job(jid):
        raise HTTPException(404)
    bg.add_task(pipeline.run, jid)
    return {"started": True}


@app.get("/api/jobs")
def jobs():
    return db.list_jobs()


@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = db.get_job(jid)
    if not j:
        raise HTTPException(404)
    return j


@app.delete("/api/jobs/{jid}")
def delete_job(jid: str):
    if not db.get_job(jid):
        raise HTTPException(404, "Study set not found")
    db.delete_job(jid)
    rag._cache.pop(jid, None)
    return {"ok": True, "deleted": jid}


# ---------------- teacher desk ----------------
@app.get("/api/teacher/open/{code}")
def teacher_open(code: str):
    """Open any study set by its Chat Code, independent of what the student has selected."""
    code = norm_code(code)
    if not CODE_RE.fullmatch(code):
        raise HTTPException(400, "A Chat Code is 8 letters/numbers, for example 850ed841")
    j = db.get_job(code)
    if not j:
        raise HTTPException(404, "No study set found for this Chat Code")
    return j


class QuizEdit(BaseModel):
    remove_ids: List[str]


@app.put("/api/jobs/{jid}/quiz")
def edit_quiz(jid: str, body: QuizEdit, x_chat_code: str = Header(None)):
    need_code(jid, x_chat_code)
    j = db.get_job(jid)
    if not j:
        raise HTTPException(404, "Study set not found")
    if j["status"] != "awaiting_approval":
        raise HTTPException(409, "Study set is not awaiting approval")
    db.update(jid, quiz=[q for q in j["quiz"] if q["id"] not in body.remove_ids])
    db.log(jid, "Teacher", f"Removed {', '.join(body.remove_ids)}")
    return {"ok": True}


class Decision(BaseModel):
    teacher: str
    comment: str = ""


def _clean_decision(body: Decision, comment_required: bool):
    teacher = body.teacher.strip()
    comment = body.comment.strip()
    if not teacher:
        raise HTTPException(422, "Teacher name is required")
    if len(teacher) > 80 or len(comment) > 2000:
        raise HTTPException(422, "Name or comment is too long")
    if comment_required and not comment:
        raise HTTPException(422, "A comment explaining the requested changes is required")
    return teacher, comment


@app.post("/api/jobs/{jid}/approve")
async def approve(jid: str, body: Decision, x_chat_code: str = Header(None)):
    need_code(jid, x_chat_code)
    j = db.get_job(jid)
    if not j:
        raise HTTPException(404, "Study set not found")
    teacher, comment = _clean_decision(body, comment_required=False)
    if j["status"] != "awaiting_approval":
        raise HTTPException(409, "Study set is not awaiting approval")
    if not j["quiz"]:
        raise HTTPException(409, "Quiz is empty")
    if any(q.get("status") == "flagged" for q in j["quiz"]):
        raise HTTPException(409, "Remove or fix flagged (unsupported) questions before approving")

    j["approval"] = {"teacher": teacher, "comment": comment, "decision": "approved"}
    md = pipeline.to_markdown(j)
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(N8N_STORE_WEBHOOK, json={
                "job_id": jid, "title": j["title"], "teacher": teacher,
                "markdown": md, "quiz": j["quiz"], "notes": j["notes"]})
            r.raise_for_status()
            stored = r.json()
    except Exception as e:
        raise HTTPException(502, f"n8n storage failed: {e}")

    saved = db.decide(jid, "approved", {**j["approval"], "stored": stored}, j["title"])
    if not saved:
        raise HTTPException(409, "Study set was already decided")
    db.log(jid, "n8n", "Approved output stored")
    db.log(jid, "Teacher", f"Approved by {teacher}")
    return {"ok": True, "stored": stored}


@app.post("/api/jobs/{jid}/reject")
def reject(jid: str, body: Decision, x_chat_code: str = Header(None)):
    need_code(jid, x_chat_code)
    j = db.get_job(jid)
    if not j:
        raise HTTPException(404, "Study set not found")
    teacher, comment = _clean_decision(body, comment_required=True)
    if j["status"] != "awaiting_approval":
        raise HTTPException(409, "Study set is not awaiting approval")
    saved = db.decide(jid, "rejected",
                      {"teacher": teacher, "comment": comment, "decision": "rejected"}, j["title"])
    if not saved:
        raise HTTPException(409, "Study set was already decided")
    db.log(jid, "Teacher", f"Requested changes ({teacher}): {comment}")
    return {"ok": True}


# ---------------- notifications ----------------
@app.get("/api/notifications")
def notifications():
    return db.list_notifications()


class ReadBody(BaseModel):
    ids: List[int]


@app.post("/api/notifications/read")
def notifications_read(body: ReadBody):
    db.mark_read(body.ids)
    return {"ok": True}


app.mount(
    "/",
    StaticFiles(directory=str(Path(__file__).resolve().parents[2] / "frontend"), html=True),
    name="frontend",
)