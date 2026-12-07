<<<<<<< HEAD
# Study Atelier

## Run
cd backend
python -m venv .venv && .venv\Scripts\activate      (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env      (then set ANTHROPIC_API_KEY)

Terminal 1 (A2A specialist):  uvicorn specialist.server:app --port 9001
Terminal 2 (main app):        uvicorn app.main:app --port 8000 --reload
Terminal 3 (n8n):             npx n8n      -> import n8n/workflow.json, activate it

Open http://localhost:8000
=======
# Quiz-Generator
>>>>>>> e6012a3eabfab903f085bd112234000e5f0d0ec2
