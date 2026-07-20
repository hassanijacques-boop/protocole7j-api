from fastapi import FastAPI, APIRouter, HTTPException, Depends
from starlette.middleware.cors import CORSMiddleware
import os, logging, uuid, bcrypt, jwt, asyncio, aiosqlite
from datetime import datetime, timezone, timedelta
from pydantic import BaseModel
from typing import List, Optional

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

DB_PATH = os.environ.get('DB_PATH', '/var/data/protocole7j.db')
JWT_SECRET = os.environ.get('JWT_SECRET', 'p7j-secret-key')
JWT_EXPIRY = 7

# Ensure DB directory exists
# /tmp already exists

app = FastAPI(title="Protocole 7J API")
api = APIRouter(prefix="/api")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"])

@app.get("/")
@app.get("/health")
async def root():
    return {"status": "ok", "version": "2.0.0", "db": "sqlite"}

# ========================== DATABASE ==========================

async def get_db():
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    return db

async def init_db():
    db = await get_db()
    await db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY, email TEXT UNIQUE, name TEXT,
            password TEXT, created_at TEXT,
            has_pack INTEGER DEFAULT 0, pack_start_date TEXT, current_day INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS diagnostics (
            diagnostic_id TEXT PRIMARY KEY, user_id TEXT,
            djism_score REAL, aql_score REAL, nafs_score REAL, qalb_score REAL,
            is_initial INTEGER DEFAULT 1, unstable_poles TEXT, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS progress (
            user_id TEXT, day INTEGER, missions_completed TEXT DEFAULT '[]',
            briefing_done INTEGER DEFAULT 0, sos_count INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, day)
        );
    """)
    await db.commit()
    await db.close()
    logger.info("Database initialized")

# ========================== MODELS ==========================

class UserCreate(BaseModel):
    email: str; password: str; name: str

class UserLogin(BaseModel):
    email: str; password: str

class DiagnosticAnswer(BaseModel):
    question_id: int; score: int

class DiagnosticSubmit(BaseModel):
    answers: List[DiagnosticAnswer]

class MissionComplete(BaseModel):
    day: int; mission_title: str

class BriefingDone(BaseModel):
    day: int

class SOSModel(BaseModel):
    day: int

# ========================== AUTH ==========================

DIAGNOSTIC_QUESTIONS = [
    {"id":1,"pole":"Djism","q":"Je me réveille avec une énergie suffisante."},
    {"id":2,"pole":"Djism","q":"Mon sommeil est réparateur."},
    {"id":3,"pole":"Djism","q":"Je maintiens un effort physique sans m'épuiser."},
    {"id":4,"pole":"Djism","q":"Je prends soin de mon corps."},
    {"id":5,"pole":"Aql","q":"Je me concentre longtemps sans distraction."},
    {"id":6,"pole":"Aql","q":"Je prends des décisions rapidement."},
    {"id":7,"pole":"Aql","q":"Je contrôle mes pensées et évite les ruminations."},
    {"id":8,"pole":"Aql","q":"J'apprends facilement de nouvelles choses."},
    {"id":9,"pole":"Nafs","q":"Je résiste aux tentations."},
    {"id":10,"pole":"Nafs","q":"Je reconnais mes erreurs."},
    {"id":11,"pole":"Nafs","q":"Je peux attendre pour une récompense."},
    {"id":12,"pole":"Nafs","q":"Je maîtrise ma colère."},
    {"id":13,"pole":"Qalb","q":"Je ressens une paix intérieure."},
    {"id":14,"pole":"Qalb","q":"Je suis connecté à plus grand que moi."},
    {"id":15,"pole":"Qalb","q":"Je connais ma direction de vie."},
]

MISSIONS = {
    1: [{"pole":"Djism","title":"Marche consciente","desc":"Marche 20 min dehors sans téléphone."},
        {"pole":"Aql","title":"Nettoyage mental","desc":"Écris tout ce qui te traverse l'esprit 5 min."},
        {"pole":"Nafs","title":"Défi","desc":"Identifie ta tentation n°1 et résiste-y."},
        {"pole":"Qalb","title":"Gratitude","desc":"Écris 3 choses pour lesquelles tu es reconnaissant."}],
    2: [{"pole":"Djism","title":"Étirements","desc":"10 min d'étirements au réveil."},
        {"pole":"Aql","title":"Focus 25 min","desc":"Travaille sans interruption."},
        {"pole":"Nafs","title":"Dire non","desc":"Refuse poliment ce que tu ne veux pas faire."},
        {"pole":"Qalb","title":"Lecture","desc":"Lis un passage qui élève ton âme."}],
    3: [{"pole":"Djism","title":"Hydratation","desc":"Bois 2 verres d'eau dès le réveil."},
        {"pole":"Aql","title":"Monotâche","desc":"Termine une tâche avant d'en commencer une autre."},
        {"pole":"Nafs","title":"Levé immédiat","desc":"Lève-toi dans les 5 secondes au réveil."},
        {"pole":"Qalb","title":"Connexion","desc":"Envoie un message sincère à quelqu'un."}],
    4: [{"pole":"Djism","title":"Respiration","desc":"Inspire 4s, bloque 7s, expire 8s. 5 cycles."},
        {"pole":"Aql","title":"Apprends","desc":"Regarde une vidéo éducative 10 min."},
        {"pole":"Nafs","title":"Range","desc":"Range ton espace 15 min."},
        {"pole":"Qalb","title":"Méditation","desc":"5 min en silence. Observe tes pensées."}],
    5: [{"pole":"Djism","title":"Exercice","desc":"15 min d'exercice : pompes, squats, gainage."},
        {"pole":"Aql","title":"Planifie","desc":"Écris les 3 priorités de demain."},
        {"pole":"Nafs","title":"Journal","desc":"Note chaque tentation à laquelle tu as résisté."},
        {"pole":"Qalb","title":"Pardon","desc":"Pardonne à quelqu'un dans ton cœur."}],
    6: [{"pole":"Djism","title":"Marche rapide","desc":"30 min de marche rapide."},
        {"pole":"Aql","title":"Solutions","desc":"Prends un problème, écris 3 solutions."},
        {"pole":"Nafs","title":"Routine","desc":"Suis ta routine parfaitement aujourd'hui."},
        {"pole":"Qalb","title":"Sadaqah","desc":"Donne sans rien attendre en retour."}],
    7: [{"pole":"Djism","title":"Bilan physique","desc":"Comment te sens-tu par rapport au jour 1 ?"},
        {"pole":"Aql","title":"Bilan mental","desc":"Qu'as-tu appris sur ton esprit ?"},
        {"pole":"Nafs","title":"Bilan discipline","desc":"Quelle force as-tu découverte ?"},
        {"pole":"Qalb","title":"Célébration","desc":"Célèbre ta semaine !"}],
}

BRIEFING_AUDIOS = {
    1:"https://docs.google.com/uc?export=download&id=1PAE4l2EbOR3R4qXOJc77BMFmlfi10SB6",
    2:"https://docs.google.com/uc?export=download&id=1pZ6D4N7HymSyOP79As68_e3YksKO6Ka1",
    3:"https://docs.google.com/uc?export=download&id=1roKE7vhMFK5rg1EAYD08Ub5xGLAXRDrs",
    4:"https://docs.google.com/uc?export=download&id=1MeTG1IQxQnZFoM7V3_Jy10MuJju5naLB",
    5:"https://docs.google.com/uc?export=download&id=1XwGkxlR7UNFVFSssxmDrPY2vEFs6pouF",
    6:"https://docs.google.com/uc?export=download&id=1Lj8IsbjD0z-ReBWqGhsZw3A3hCiVvmYn",
    7:"https://docs.google.com/uc?export=download&id=1vuH6Y5c1eceXLhSdeHdFJEvcZQAVI9a1",
}

def create_token(user_id: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=JWT_EXPIRY)
    return jwt.encode({"sub": user_id, "exp": exp}, JWT_SECRET, algorithm="HS256")

def verify_token(token: str) -> Optional[str]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])["sub"]
    except:
        return None

async def get_current_user(authorization: str = ""):
    if not authorization.startswith("Bearer "):
        return None
    user_id = verify_token(authorization[7:])
    if not user_id:
        return None
    db = await get_db()
    cursor = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    row = await cursor.fetchone()
    await db.close()
    if row:
        return dict(row)
    return None

async def require_user(authorization: str = ""):
    user = await get_current_user(authorization)
    if not user:
        raise HTTPException(401, "Non authentifié")
    return user

# ========================== AUTH ROUTES ==========================

@api.post("/auth/register")
async def register(data: UserCreate):
    email = data.email.lower().strip()
    db = await get_db()
    cursor = await db.execute("SELECT user_id FROM users WHERE email=?", (email,))
    if await cursor.fetchone():
        await db.close()
        raise HTTPException(400, "Email déjà utilisé")
    user_id = f"u_{uuid.uuid4().hex[:12]}"
    hashed = bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()).decode()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute("INSERT INTO users VALUES (?,?,?,?,?,0,NULL,0)",
                     (user_id, email, data.name, hashed, now))
    await db.commit()
    await db.close()
    token = create_token(user_id)
    return {"token": token, "user": {"user_id": user_id, "email": email, "name": data.name,
            "has_pack": False, "pack_start_date": None, "current_day": 0}}

@api.post("/auth/login")
async def login(data: UserLogin):
    email = data.email.lower().strip()
    db = await get_db()
    cursor = await db.execute("SELECT * FROM users WHERE email=?", (email,))
    row = await cursor.fetchone()
    await db.close()
    if not row or not bcrypt.checkpw(data.password.encode(), row["password"].encode()):
        raise HTTPException(401, "Email ou mot de passe incorrect")
    u = dict(row)
    token = create_token(u["user_id"])
    return {"token": token, "user": {k: u[k] for k in ["user_id","email","name","has_pack","pack_start_date","current_day"]}}

@api.get("/auth/me")
async def me(user: dict = Depends(require_user)):
    return {"user": user}

# ========================== DIAGNOSTIC ==========================

@api.get("/diagnostic/questions")
async def get_questions():
    return {"questions": DIAGNOSTIC_QUESTIONS}

@api.post("/diagnostic/submit")
async def submit_diagnostic(data: DiagnosticSubmit, user: dict = Depends(require_user)):
    scores = {"Djism": [], "Aql": [], "Nafs": [], "Qalb": []}
    for a in data.answers:
        q = next((q for q in DIAGNOSTIC_QUESTIONS if q["id"] == a.question_id), None)
        if q:
            scores[q["pole"]].append(a.score * 10)
    result = {
        "diagnostic_id": f"diag_{uuid.uuid4().hex[:12]}",
        "user_id": user["user_id"],
        "djism_score": sum(scores["Djism"])/len(scores["Djism"]) if scores["Djism"] else 0,
        "aql_score": sum(scores["Aql"])/len(scores["Aql"]) if scores["Aql"] else 0,
        "nafs_score": sum(scores["Nafs"])/len(scores["Nafs"]) if scores["Nafs"] else 0,
        "qalb_score": sum(scores["Qalb"])/len(scores["Qalb"]) if scores["Qalb"] else 0,
        "is_initial": 1, "unstable_poles": "",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    unstable = []
    for p, s in [("Djism",result["djism_score"]),("Aql",result["aql_score"]),
                  ("Nafs",result["nafs_score"]),("Qalb",result["qalb_score"])]:
        if s < 50: unstable.append(p)
    result["unstable_poles"] = ",".join(unstable)

    db = await get_db()
    cursor = await db.execute("SELECT COUNT(*) as c FROM diagnostics WHERE user_id=?", (user["user_id"],))
    count = (await cursor.fetchone())["c"]
    result["is_initial"] = 1 if count == 0 else 0

    await db.execute("INSERT INTO diagnostics VALUES (?,?,?,?,?,?,?,?,?)",
        (result["diagnostic_id"], result["user_id"], result["djism_score"],
         result["aql_score"], result["nafs_score"], result["qalb_score"],
         result["is_initial"], result["unstable_poles"], result["created_at"]))
    await db.commit()
    await db.close()
    return result

@api.get("/diagnostic/latest")
async def latest_diagnostic(user: dict = Depends(require_user)):
    db = await get_db()
    cursor = await db.execute(
        "SELECT * FROM diagnostics WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
        (user["user_id"],))
    row = await cursor.fetchone()
    await db.close()
    return dict(row) if row else {}

# ========================== PACK ==========================

@api.post("/pack/activate")
async def activate_pack(user: dict = Depends(require_user)):
    db = await get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute("UPDATE users SET has_pack=1, pack_start_date=?, current_day=1 WHERE user_id=?",
                     (now, user["user_id"]))
    await db.commit()
    await db.close()
    return {"message": "Pack activé !", "current_day": 1}

# ========================== MISSIONS ==========================

@api.get("/missions/{day}")
async def get_missions(day: int, user: dict = Depends(require_user)):
    if not user.get("has_pack"):
        raise HTTPException(403, "Pack 7 jours requis")
    missions = MISSIONS.get(day, MISSIONS[1])
    briefing_url = BRIEFING_AUDIOS.get(day, "")
    db = await get_db()
    cursor = await db.execute("SELECT * FROM progress WHERE user_id=? AND day=?", (user["user_id"], day))
    row = await cursor.fetchone()
    await db.close()
    progress = dict(row) if row else {}
    if progress and progress.get("missions_completed"):
        import json
        progress["missions_completed"] = json.loads(progress["missions_completed"])
    return {"day": day, "missions": missions, "briefing_url": briefing_url, "progress": progress}

@api.post("/missions/complete")
async def complete_mission(data: MissionComplete, user: dict = Depends(require_user)):
    import json
    db = await get_db()
    cursor = await db.execute("SELECT * FROM progress WHERE user_id=? AND day=?", (user["user_id"], data.day))
    row = await cursor.fetchone()
    if row:
        missions = json.loads(row["missions_completed"])
        if data.mission_title not in missions:
            missions.append(data.mission_title)
        await db.execute("UPDATE progress SET missions_completed=? WHERE user_id=? AND day=?",
                        (json.dumps(missions), user["user_id"], data.day))
    else:
        await db.execute("INSERT INTO progress VALUES (?,?,?,0,0)",
                        (user["user_id"], data.day, json.dumps([data.mission_title])))
    await db.commit()
    # Update current day
    await db.execute("UPDATE users SET current_day=MAX(current_day,?) WHERE user_id=?", (data.day, user["user_id"]))
    await db.commit()
    await db.close()
    return {"status": "ok"}

@api.post("/missions/briefing")
async def mark_briefing(data: BriefingDone, user: dict = Depends(require_user)):
    import json
    db = await get_db()
    cursor = await db.execute("SELECT * FROM progress WHERE user_id=? AND day=?", (user["user_id"], data.day))
    row = await cursor.fetchone()
    if row:
        await db.execute("UPDATE progress SET briefing_done=1 WHERE user_id=? AND day=?",
                        (user["user_id"], data.day))
    else:
        await db.execute("INSERT INTO progress VALUES (?,?,?,1,0)",
                        (user["user_id"], data.day, json.dumps([])))
    await db.commit()
    await db.close()
    return {"status": "ok"}

@api.post("/missions/sos")
async def use_sos(data: SOSModel, user: dict = Depends(require_user)):
    import json
    db = await get_db()
    cursor = await db.execute("SELECT * FROM progress WHERE user_id=? AND day=?", (user["user_id"], data.day))
    row = await cursor.fetchone()
    if row:
        await db.execute("UPDATE progress SET sos_count=sos_count+1 WHERE user_id=? AND day=?",
                        (user["user_id"], data.day))
    else:
        await db.execute("INSERT INTO progress VALUES (?,?,?,0,1)",
                        (user["user_id"], data.day, json.dumps([])))
    await db.commit()
    await db.close()
    return {"status": "ok"}

@api.get("/progress")
async def get_progress(user: dict = Depends(require_user)):
    import json
    db = await get_db()
    cursor = await db.execute("SELECT * FROM progress WHERE user_id=?", (user["user_id"],))
    rows = await cursor.fetchall()
    progress = []
    for row in rows:
        d = dict(row)
        if d.get("missions_completed"):
            d["missions_completed"] = json.loads(d["missions_completed"])
        progress.append(d)
    cursor2 = await db.execute("SELECT * FROM users WHERE user_id=?", (user["user_id"],))
    u = dict(await cursor2.fetchone())
    await db.close()
    return {"user": u, "progress": progress, "missions_template": MISSIONS}

@api.get("/health")
async def api_health():
    return {"status": "ok", "version": "2.0.0", "db": "sqlite"}

app.include_router(api)

# Initialize DB on startup
@app.on_event("startup")
async def startup():
    await init_db()
