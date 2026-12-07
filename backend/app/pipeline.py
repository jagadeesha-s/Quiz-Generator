from . import a2a_client, db
from .agents import accuracy_reviewer, content_analyst, quiz_creator
from .config import MAX_REVISIONS


def run(job_id: str):
    try:
        job = db.get_job(job_id)
        db.update(job_id, status="running", stage="analyst")
        db.log(job_id, "n8n", "Workflow triggered generation")

        db.log(job_id, "Content Analyst", "Retrieving excerpts & building study notes…")
        analysis = content_analyst.analyze(job_id)
        db.update(job_id, notes=analysis, stage="quiz")
        db.log(job_id, "Content Analyst", f"{len(analysis.get('topics', []))} topics, {len(analysis.get('glossary', []))} terms")

        db.log(job_id, "Quiz Creator", "Drafting grounded questions…")
        questions = quiz_creator.create(job_id, analysis, job["num_q"], job["difficulty"])
        db.update(job_id, quiz=questions, stage="review")
        db.log(job_id, "Quiz Creator", f"{len(questions)} questions drafted")

        card = a2a_client.agent_card()
        report = {"specialist": card["name"] if card else "offline", "rounds": []}

        for rnd in range(MAX_REVISIONS + 1):
            db.update(job_id, stage="review")
            db.log(job_id, "Accuracy Reviewer", f"Review round {rnd + 1} (RAG + A2A specialist)")
            flagged = []
            for q in questions:
                if q.get("review", {}).get("final") == "supported":
                    continue
                q["review"] = accuracy_reviewer.review(job_id, q)
                if q["review"]["final"] != "supported":
                    flagged.append(q)
            report["rounds"].append({"round": rnd + 1, "unsupported": [q["id"] for q in flagged]})
            db.update(job_id, quiz=questions, report=report)

            if not flagged:
                db.log(job_id, "Accuracy Reviewer", "All questions supported ✔")
                break
            if rnd == MAX_REVISIONS:
                for q in flagged:
                    q["status"] = "flagged"
                db.log(job_id, "Accuracy Reviewer", f"{len(flagged)} still unsupported — flagged for teacher")
                break

            db.update(job_id, stage="revise")
            db.log(job_id, "Quiz Creator", f"Revising {len(flagged)} unsupported question(s)")
            for q in flagged:
                i = questions.index(q)
                questions[i] = quiz_creator.revise(job_id, q, q["review"]["reason"])
            db.update(job_id, quiz=questions)

        db.update(job_id, quiz=questions, report=report, status="awaiting_approval", stage="approval")
        db.log(job_id, "System", "Waiting for teacher approval")
    except Exception as e:
        db.update(job_id, status="failed")
        db.log(job_id, "System", f"Failed: {e}")


def to_markdown(job: dict) -> str:
    n = job["notes"] or {}
    md = [f"# {job['title']}", "", "## Summary", n.get("summary", ""), ""]
    for t in n.get("topics", []):
        md += [f"### {t['title']}"] + [f"- {p}" for p in t["key_points"]]
        md += [f"  _Sources: {', '.join(t.get('sources', []))}_", ""]
    md += ["## Glossary"] + [f"- **{g['term']}**: {g['definition']}" for g in n.get("glossary", [])]
    md += ["", "## Quiz"]
    for i, q in enumerate(job["quiz"] or [], 1):
        md += [f"{i}. {q['question']}"]
        md += [f"   {'ABCD'[j]}. {o}" for j, o in enumerate(q["options"])]
        md += [f"   **Answer:** {'ABCD'[q['answer_index']]} — {q['explanation']} _({', '.join(q['source_ids'])})_", ""]
    ap = job.get("approval") or {}
    md += ["---", f"Approved by {ap.get('teacher', '')} — {ap.get('comment', '')}"]
    return "\n".join(md)