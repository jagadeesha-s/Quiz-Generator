import glob
import json
import os
import re
import sqlite3
import time
import uuid

from .config import DB_PATH, UPLOAD_DIR

JSON_FIELDS = ("notes", "quiz", "report", "log", "approval")


def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, title TEXT, status TEXT, stage TEXT,
            num_q INTEGER, difficulty TEXT,
            notes TEXT, quiz TEXT, report TEXT, log TEXT, approval TEXT,
            created REAL)"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS chunks(
            job_id TEXT, n INTEGER, source TEXT, text TEXT)"""
        )
        # Safe migration: new table only, existing data is untouched
        c.execute(
            """CREATE TABLE IF NOT EXISTS notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT, title TEXT, decision TEXT, teacher TEXT, comment TEXT,
            created REAL, is_read INTEGER DEFAULT 0)"""
        )
        c.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_notif_job_decision ON notifications(job_id, decision)"
        )


def _row(r):
    if not r:
        return None
    d = dict(r)
    for f in JSON_FIELDS:
        d[f] = json.loads(d[f]) if d.get(f) else None
    return d


def create_job(title, num_q, difficulty):
    jid = uuid.uuid4().hex[:8]
    with conn() as c:
        c.execute(
            "INSERT INTO jobs(id,title,status,stage,num_q,difficulty,log,created) VALUES(?,?,?,?,?,?,?,?)",
            (jid, title, "uploaded", "intake", num_q, difficulty, "[]", time.time()),
        )
    return jid


def get_job(jid):
    with conn() as c:
        return _row(c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def list_jobs():
    with conn() as c:
        rows = c.execute(
            "SELECT id,title,status,stage,created FROM jobs ORDER BY created DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def update(jid, **kw):
    sets, vals = [], []
    for k, v in kw.items():
        sets.append(f"{k}=?")
        vals.append(json.dumps(v) if k in JSON_FIELDS else v)
    vals.append(jid)
    with conn() as c:
        c.execute(f"UPDATE jobs SET {','.join(sets)} WHERE id=?", vals)


def log(jid, agent, msg):
    job = get_job(jid)
    if not job:
        return
    entries = job["log"] or []
    entries.append({"t": time.strftime("%H:%M:%S"), "agent": agent, "msg": msg})
    update(jid, log=entries)


def delete_job(jid):
    """Delete one study set: job row, RAG chunks, notifications and uploaded files."""
    if not re.fullmatch(r"[0-9a-f]{8}", jid or ""):
        return False
    with conn() as c:
        c.execute("DELETE FROM chunks WHERE job_id=?", (jid,))
        c.execute("DELETE FROM notifications WHERE job_id=?", (jid,))
        c.execute("DELETE FROM jobs WHERE id=?", (jid,))
    pattern = os.path.join(glob.escape(UPLOAD_DIR), f"{jid}_*")
    for path in glob.glob(pattern):
        try:
            os.remove(path)
        except OSError:
            pass
    return True


# ---------------- teacher decisions & notifications ----------------
def decide(jid, status, approval, title):
    """Atomically record a teacher decision (only if still awaiting approval)
    and create exactly one notification for it. Returns the saved approval or None."""
    now = time.time()
    approval = {**approval, "decided_at": now}
    decision = "approved" if status == "approved" else "changes_requested"
    stage = "stored" if status == "approved" else "approval"
    with conn() as c:
        cur = c.execute(
            "UPDATE jobs SET status=?, stage=?, approval=? WHERE id=? AND status='awaiting_approval'",
            (status, stage, json.dumps(approval), jid),
        )
        if cur.rowcount == 0:
            return None
        c.execute(
            "INSERT OR IGNORE INTO notifications(job_id,title,decision,teacher,comment,created,is_read) "
            "VALUES(?,?,?,?,?,?,0)",
            (jid, title, decision, approval.get("teacher", ""), approval.get("comment", ""), now),
        )
    return approval


def list_notifications(limit=50):
    with conn() as c:
        rows = c.execute(
            "SELECT id,job_id,title,decision,teacher,comment,created,is_read "
            "FROM notifications ORDER BY created DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        unread = c.execute("SELECT COUNT(*) FROM notifications WHERE is_read=0").fetchone()[0]
    return {"unread": unread, "items": [dict(r) for r in rows]}


def mark_read(ids):
    ids = [int(i) for i in ids]
    if not ids:
        return
    marks = ",".join("?" * len(ids))
    with conn() as c:
        c.execute(f"UPDATE notifications SET is_read=1 WHERE id IN ({marks})", ids)