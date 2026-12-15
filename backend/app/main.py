import os
import shutil
from pathlib import Path
from typing import List

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, pipeline, rag
from .config import (ALLOW_DIRECT_FALLBACK, BACKEND_URL, N8N_GENERATE_WEBHOOK,
                     N8N_STORE_WEBHOOK, TEACHER_PIN, UPLOAD_DIR)

app = FastAPI(title="Study Atelier")
db.init()


def need_teacher(pin):
    if pin != TEACHER_PIN:
        raise HTTPException(401, "Invalid teacher PIN")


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

class QuizEdit(BaseModel):
    remove_ids: List[str]


@app.put("/api/jobs/{jid}/quiz")
def edit_quiz(jid: str, body: QuizEdit, x_teacher_pin: str = Header(None)):
    need_teacher(x_teacher_pin)
    j = db.get_job(jid)
    if j["status"] != "awaiting_approval":
        raise HTTPException(409, "Job is not awaiting approval")
    db.update(jid, quiz=[q for q in j["quiz"] if q["id"] not in body.remove_ids])
    db.log(jid, "Teacher", f"Removed {', '.join(body.remove_ids)}")
    return {"ok": True}


class Decision(BaseModel):
    teacher: str
    comment: str = ""


@app.post("/api/jobs/{jid}/approve")
async def approve(jid: str, body: Decision, x_teacher_pin: str = Header(None)):
    need_teacher(x_teacher_pin)
    j = db.get_job(jid)
    if j["status"] != "awaiting_approval":
        raise HTTPException(409, "Job is not awaiting approval")
    if any(q.get("status") == "flagged" for q in j["quiz"]):
        raise HTTPException(409, "Remove or fix flagged (unsupported) questions before approving")
    if not j["quiz"]:
        raise HTTPException(409, "Quiz is empty")
    j["approval"] = {"teacher": body.teacher, "comment": body.comment, "decision": "approved"}
    md = pipeline.to_markdown(j)
    stored = None
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(N8N_STORE_WEBHOOK, json={
                "job_id": jid, "title": j["title"], "teacher": body.teacher,
                "markdown": md, "quiz": j["quiz"], "notes": j["notes"]})
            r.raise_for_status()
            stored = r.json()
    except Exception as e:
        raise HTTPException(502, f"n8n storage failed: {e}")
    j["approval"]["stored"] = stored
    db.update(jid, status="approved", stage="stored", approval=j["approval"])
    db.log(jid, "n8n", "Approved output stored")
    return {"ok": True, "stored": stored}


@app.post("/api/jobs/{jid}/reject")
def reject(jid: str, body: Decision, x_teacher_pin: str = Header(None)):
    need_teacher(x_teacher_pin)
    db.update(jid, status="rejected", stage="approval",
              approval={"teacher": body.teacher, "comment": body.comment, "decision": "rejected"})
    db.log(jid, "Teacher", f"Rejected: {body.comment}")
    return {"ok": True}


app.mount(
    "/",
    StaticFiles(directory=str(Path(__file__).resolve().parents[2] / "frontend"), html=True),
    name="frontend",
)