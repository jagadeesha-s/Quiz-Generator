from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from . import db

_cache = {}


def extract_text(path: str) -> str:
    if path.lower().endswith(".pdf"):
        reader = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def chunk(text: str, size: int = 900, overlap: int = 150):
    text = " ".join(text.split())
    out, i = [], 0
    while i < len(text):
        out.append(text[i : i + size])
        i += size - overlap
    return [c for c in out if len(c.strip()) > 60]


def ingest(job_id: str, path: str, name: str) -> int:
    parts = chunk(extract_text(path))
    with db.conn() as c:
        n = c.execute("SELECT COUNT(*) FROM chunks WHERE job_id=?", (job_id,)).fetchone()[0]
        for i, p in enumerate(parts, start=n + 1):
            c.execute("INSERT INTO chunks VALUES(?,?,?,?)", (job_id, i, name, p))
    _cache.pop(job_id, None)
    return len(parts)


def _load(job_id):
    with db.conn() as c:
        rows = c.execute(
            "SELECT n,source,text FROM chunks WHERE job_id=? ORDER BY n", (job_id,)
        ).fetchall()
    if not rows:
        raise ValueError("No indexed material for this job")
    if job_id in _cache and len(_cache[job_id]["rows"]) == len(rows):
        return _cache[job_id]
    chunks = [{"id": f"S{r['n']}", "source": r["source"], "text": r["text"]} for r in rows]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    mat = vec.fit_transform([c["text"] for c in chunks])
    _cache[job_id] = {"rows": rows, "chunks": chunks, "vec": vec, "mat": mat}
    return _cache[job_id]


def retrieve(job_id: str, query: str, k: int = 5):
    idx = _load(job_id)
    sims = cosine_similarity(idx["vec"].transform([query]), idx["mat"])[0]
    top = sims.argsort()[::-1][:k]
    return [{**idx["chunks"][i], "score": round(float(sims[i]), 3)} for i in top if sims[i] > 0]


def sample(job_id: str, limit: int = 14):
    chunks = _load(job_id)["chunks"]
    if len(chunks) <= limit:
        return chunks
    step = len(chunks) / limit
    return [chunks[int(i * step)] for i in range(limit)]


def fmt(chunks) -> str:
    return "\n\n".join(f"[{c['id']}] ({c['source']})\n{c['text']}" for c in chunks)