from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, Depends
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os, logging, uuid, bcrypt, jwt
from datetime import datetime, timezone, timedelta
from pydantic import BaseModel, Field
from typing import List, Optional

load_dotenv()
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# MongoDB
mongo_url = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
db_name = os.environ.get('DB_NAME', 'protocole7j')
client = AsyncIOMotorClient(mongo_url)
db = client[db_name]

# JWT Secret
JWT_SECRET = os.environ.get('JWT_SECRET', 'protocole7j-secret-key-change-in-production')
JWT_EXPIRY = 7  # days

app = FastAPI(title="Protocole 7J API")
api = APIRouter(prefix="/api")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
@app.get("/health")
async def root_health():
    return {"status": "ok", "app": "Protocole 7J API", "version": "2.0.0"}

# ========================== MODELS ==========================

class UserCreate(BaseModel):
    email: str
    password: str
    name: str

class UserLogin(BaseModel):
    email: str
    password: str

class UserResponse(BaseModel):
    user_id: str
    email: str
    name: str
    created_at: str
    has_pack: bool = False
    pack_start_date: Optional[str] = None
    current_day: int = 0

# Diagnostic
class DiagnosticAnswer(BaseModel):
    question_id: int
    score: int

class DiagnosticSubmit(BaseModel):
    answers: List[DiagnosticAnswer]

# Progress
class MissionComplete(BaseModel):
    day: int
    mission_title: str

class BriefingDone(BaseModel):
    day: int

class SOS(BaseModel):
    day: int

# ========================== DIAGNOSTIC QUESTIONS ==========================

DIAGNOSTIC_QUESTIONS = [
    {"id": 1, "pole": "Djism", "question_fr": "Je me réveille chaque matin avec une énergie suffisante."},
    {"id": 2, "pole": "Djism", "question_fr": "Mon sommeil est réparateur et je m'endors facilement."},
    {"id": 3, "pole": "Djism", "question_fr": "Je suis capable de maintenir un effort physique sans m'épuiser rapidement."},
    {"id": 4, "pole": "Djism", "question_fr": "Je prends soin de mon corps (alimentation, exercice, repos)."},
    {"id": 5, "pole": "Aql", "question_fr": "Je peux me concentrer longtemps sans être distrait."},
    {"id": 6, "pole": "Aql", "question_fr": "Je prends des décisions rapidement sans douter excessivement."},
    {"id": 7, "pole": "Aql", "question_fr": "Je contrôle mes pensées et j'évite les ruminations négatives."},
    {"id": 8, "pole": "Aql", "question_fr": "J'apprends facilement de nouvelles choses et je retiens bien."},
    {"id": 9, "pole": "Nafs", "question_fr": "Je résiste facilement aux tentations qui me nuisent."},
    {"id": 10, "pole": "Nafs", "question_fr": "Je reconnais mes erreurs sans que mon ego me bloque."},
    {"id": 11, "pole": "Nafs", "question_fr": "Je peux attendre pour obtenir une récompense plutôt que céder à la gratification immédiate."},
    {"id": 12, "pole": "Nafs", "question_fr": "Je maîtrise ma colère et mes émotions négatives."},
    {"id": 13, "pole": "Qalb", "question_fr": "Je ressens régulièrement une paix intérieure et une sérénité."},
    {"id": 14, "pole": "Qalb", "question_fr": "Je me sens connecté à quelque chose de plus grand que moi."},
    {"id": 15, "pole": "Qalb", "question_fr": "Je connais ma direction de vie et ce qui donne du sens à mes actions."},
]

MISSIONS = {
    1: [{"pole": "Djism", "title": "Marche consciente", "desc": "Marche 20 min dehors sans téléphone."},
        {"pole": "Aql", "title": "Nettoyage mental", "desc": "Écris tout ce qui te traverse l'esprit pendant 5 min."},
        {"pole": "Nafs", "title": "Défi", "desc": "Identifie ta tentation n°1 et résiste-y aujourd'hui."},
        {"pole": "Qalb", "title": "Gratitude", "desc": "Écris 3 choses pour lesquelles tu es reconnaissant."}],
    2: [{"pole": "Djism", "title": "Étirements", "desc": "10 min d'étirements au réveil."},
        {"pole": "Aql", "title": "Focus 25 min", "desc": "Travaille sans interruption sur ta priorité."},
        {"pole": "Nafs", "title": "Dire non", "desc": "Refuse poliment quelque chose que tu ne veux pas faire."},
        {"pole": "Qalb", "title": "Lecture", "desc": "Lis un passage qui élève ton âme."}],
    3: [{"pole": "Djism", "title": "Hydratation", "desc": "Bois 2 verres d'eau dès le réveil."},
        {"pole": "Aql", "title": "Monotâche", "desc": "Pas de multitâche. Termine une tâche avant d'en commencer une autre."},
        {"pole": "Nafs", "title": "Levé immédiat", "desc": "Au réveil, lève-toi dans les 5 secondes."},
        {"pole": "Qalb", "title": "Connexion", "desc": "Envoie un message sincère à quelqu'un."}],
    4: [{"pole": "Djism", "title": "Respiration", "desc": "Inspire 4s, bloque 7s, expire 8s. 5 cycles."},
        {"pole": "Aql", "title": "Apprends", "desc": "Regarde une vidéo éducative de 10 min."},
        {"pole": "Nafs", "title": "Range", "desc": "Range ton espace 15 min."},
        {"pole": "Qalb", "title": "Méditation", "desc": "5 min en silence. Observe tes pensées."}],
    5: [{"pole": "Djism", "title": "Exercice", "desc": "15 min d'exercice : pompes, squats, gainage."},
        {"pole": "Aql", "title": "Planifie", "desc": "Écris les 3 priorités de demain."},
        {"pole": "Nafs", "title": "Journal", "desc": "Note chaque tentation à laquelle tu as résisté."},
        {"pole": "Qalb", "title": "Pardon", "desc": "Pardonne à quelqu'un dans ton cœur."}],
    6: [{"pole": "Djism", "title": "Marche rapide", "desc": "30 min de marche rapide."},
        {"pole": "Aql", "title": "Solutions", "desc": "Prends un problème, écris 3 solutions."},
        {"pole": "Nafs", "title": "Routine", "desc": "Suis ta routine parfaitement aujourd'hui."},
        {"pole": "Qalb", "title": "Sadaqah", "desc": "Donne quelque chose sans rien attendre en retour."}],
    7: [{"pole": "Djism", "title": "Bilan physique", "desc": "Comment te sens-tu par rapport au jour 1 ?"},
        {"pole": "Aql", "title": "Bilan mental", "desc": "Qu'as-tu appris sur ton esprit cette semaine ?"},
        {"pole": "Nafs", "title": "Bilan discipline", "desc": "Quelle force as-tu découverte ?"},
        {"pole": "Qalb", "title": "Célébration", "desc": "Célèbre ta semaine. Un bon repas, un moment de fierté."}],
}

BRIEFING_AUDIOS = {
    1: "https://docs.google.com/uc?export=download&id=1PAE4l2EbOR3R4qXOJc77BMFmlfi10SB6",
    2: "https://docs.google.com/uc?export=download&id=1pZ6D4N7HymSyOP79As68_e3YksKO6Ka1",
    3: "https://docs.google.com/uc?export=download&id=1roKE7vhMFK5rg1EAYD08Ub5xGLAXRDrs",
    4: "https://docs.google.com/uc?export=download&id=1MeTG1IQxQnZFoM7V3_Jy10MuJju5naLB",
    5: "https://docs.google.com/uc?export=download&id=1XwGkxlR7UNFVFSssxmDrPY2vEFs6pouF",
    6: "https://docs.google.com/uc?export=download&id=1Lj8IsbjD0z-ReBWqGhsZw3A3hCiVvmYn",
    7: "https://docs.google.com/uc?export=download&id=1vuH6Y5c1eceXLhSdeHdFJEvcZQAVI9a1",
}

# ========================== AUTH ==========================

def create_token(user_id: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(days=JWT_EXPIRY)
    return jwt.encode({"sub": user_id, "exp": expires}, JWT_SECRET, algorithm="HS256")

def verify_token(token: str) -> Optional[str]:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        return payload["sub"]
    except:
        return None

async def get_current_user(authorization: str = ""):
    if not authorization.startswith("Bearer "):
        return None
    user_id = verify_token(authorization[7:])
    if not user_id:
        return None
    user = await db.users.find_one({"user_id": user_id}, {"_id": 0, "password": 0})
    return user

async def require_user(authorization: str = ""):
    user = await get_current_user(authorization)
    if not user:
        raise HTTPException(401, "Non authentifié")
    return user

# ========================== AUTH ROUTES ==========================

@api.post("/auth/register")
async def register(data: UserCreate):
    email = data.email.lower().strip()
    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(400, "Cet email est déjà utilisé")
    user_id = f"u_{uuid.uuid4().hex[:12]}"
    hashed = bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()).decode()
    user = {
        "user_id": user_id, "email": email, "name": data.name,
        "password": hashed, "created_at": datetime.now(timezone.utc),
        "has_pack": False, "pack_start_date": None, "current_day": 0
    }
    await db.users.insert_one(user)
    token = create_token(user_id)
    return {"token": token, "user": {k:v for k,v in user.items() if k != "password"}}

@api.post("/auth/login")
async def login(data: UserLogin):
    email = data.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if not user or not bcrypt.checkpw(data.password.encode(), user["password"].encode()):
        raise HTTPException(401, "Email ou mot de passe incorrect")
    token = create_token(user["user_id"])
    return {"token": token, "user": {k:v for k,v in user.items() if k != "password"}}

@api.get("/auth/me")
async def get_me(user: dict = Depends(require_user)):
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
        "is_initial": True,
        "created_at": datetime.now(timezone.utc),
    }
    existing = await db.diagnostics.count_documents({"user_id": user["user_id"]})
    result["is_initial"] = (existing == 0)

    # Detect unstable poles
    unstable = []
    for pole, score in [("Djism", result["djism_score"]), ("Aql", result["aql_score"]),
                          ("Nafs", result["nafs_score"]), ("Qalb", result["qalb_score"])]:
        if score < 50:
            unstable.append(pole)
    result["unstable_poles"] = unstable

    await db.diagnostics.insert_one(result)
    return result

@api.get("/diagnostic/latest")
async def get_latest_diagnostic(user: dict = Depends(require_user)):
    diag = await db.diagnostics.find_one(
        {"user_id": user["user_id"]}, {"_id": 0}, sort=[("created_at", -1)])
    return diag or {}

# ========================== PACK ==========================

@api.post("/pack/activate")
async def activate_pack(user: dict = Depends(require_user)):
    await db.users.update_one(
        {"user_id": user["user_id"]},
        {"$set": {"has_pack": True, "pack_start_date": datetime.now(timezone.utc), "current_day": 1}}
    )
    return {"message": "Pack activé !", "current_day": 1}

# ========================== MISSIONS ==========================

@api.get("/missions/{day}")
async def get_missions(day: int, user: dict = Depends(require_user)):
    if not user.get("has_pack"):
        raise HTTPException(403, "Pack 7 jours requis")
    missions = MISSIONS.get(day, MISSIONS[1])
    briefing_url = BRIEFING_AUDIOS.get(day, "")
    # Get progress
    progress = await db.progress.find_one({"user_id": user["user_id"], "day": day}, {"_id": 0})
    return {
        "day": day,
        "missions": missions,
        "briefing_url": briefing_url,
        "progress": progress or {}
    }

@api.post("/missions/complete")
async def complete_mission(data: MissionComplete, user: dict = Depends(require_user)):
    key = f"progress:{user['user_id']}:{data.day}"
    await db.progress.update_one(
        {"user_id": user["user_id"], "day": data.day},
        {"$addToSet": {"missions_completed": data.mission_title},
         "$setOnInsert": {"user_id": user["user_id"], "day": data.day, "briefing_done": False, "sos_count": 0}},
        upsert=True
    )
    # Update current day
    await db.users.update_one(
        {"user_id": user["user_id"]},
        {"$max": {"current_day": data.day}}
    )
    return {"status": "ok"}

@api.post("/missions/briefing")
async def mark_briefing(data: BriefingDone, user: dict = Depends(require_user)):
    await db.progress.update_one(
        {"user_id": user["user_id"], "day": data.day},
        {"$set": {"briefing_done": True}},
        upsert=True
    )
    return {"status": "ok"}

@api.post("/missions/sos")
async def use_sos(data: SOS, user: dict = Depends(require_user)):
    await db.progress.update_one(
        {"user_id": user["user_id"], "day": data.day},
        {"$inc": {"sos_count": 1}},
        upsert=True
    )
    return {"status": "ok"}

@api.get("/progress")
async def get_progress(user: dict = Depends(require_user)):
    progress = await db.progress.find({"user_id": user["user_id"]}, {"_id": 0}).to_list(20)
    user_data = await db.users.find_one({"user_id": user["user_id"]}, {"_id": 0, "password": 0})
    return {
        "user": user_data,
        "progress": progress,
        "missions_template": MISSIONS
    }

# ========================== HEALTH ==========================

@api.get("/health")
async def health():
    return {"status": "ok", "version": "2.0.0"}

app.include_router(api)
