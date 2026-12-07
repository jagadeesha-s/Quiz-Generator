import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("MODEL", "claude-sonnet-4-5")
TEACHER_PIN = os.getenv("TEACHER_PIN", "1234")
SPECIALIST_URL = os.getenv("SPECIALIST_URL", "http://localhost:9001")
N8N_GENERATE_WEBHOOK = os.getenv("N8N_GENERATE_WEBHOOK", "http://localhost:5678/webhook/sq-generate")
N8N_STORE_WEBHOOK = os.getenv("N8N_STORE_WEBHOOK", "http://localhost:5678/webhook/sq-store")
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
ALLOW_DIRECT_FALLBACK = os.getenv("ALLOW_DIRECT_FALLBACK", "true").lower() == "true"
MAX_REVISIONS = int(os.getenv("MAX_REVISIONS", "2"))

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
DB_PATH = os.path.join(DATA_DIR, "atelier.db")
os.makedirs(UPLOAD_DIR, exist_ok=True)