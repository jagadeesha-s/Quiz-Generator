import glob
import json
import os
import re
import sqlite3
import time
import uuid

from .config import DB_PATH, UPLOAD_DIR
#from .config import DB_PATH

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
    """Delete one study set: job row (notes, quiz, report, log, approval),
    its RAG chunks, and its uploaded source files. Touches nothing else."""
    if not re.fullmatch(r"[0-9a-f]{8}", jid or ""):
        return False
    with conn() as c:
        c.execute("DELETE FROM chunks WHERE job_id=?", (jid,))
        c.execute("DELETE FROM jobs WHERE id=?", (jid,))
    pattern = os.path.join(glob.escape(UPLOAD_DIR), f"{jid}_*")
    for path in glob.glob(pattern):
        try:
            os.remove(path)
        except OSError:
            pass
    return True