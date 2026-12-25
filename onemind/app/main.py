"""Wiring and HTTP routes."""
import json, os
import io
import sqlite3
from pathlib import Path
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse, JSONResponse
from pydantic import BaseModel
from .db import Database, ModelRepo, ChatRepo, RagRepo, EvaluationRepo
from .providers import OllamaProvider, OpenAICompatibleProvider, ChatGPTProvider, ClaudeProvider, Gateway
from .context import Summarizer, WeatherEnricher, ContextBuilder
from .services import ChatService, SwitchTest, Exporter
from .importers import Importer, ChatGPTParser, ClaudeParser
from .rag import RagService
from .evaluation import EvaluationService
from pypdf import PdfReader

ROOT = Path(__file__).parent.parent
db = Database(ROOT / "onemind.db")
models, chats = ModelRepo(db), ChatRepo(db)
rag_repo, eval_repo = RagRepo(db), EvaluationRepo(db)
ollama = OllamaProvider(os.getenv("OLLAMA_URL", "http://localhost:11434"))
gateway = Gateway({"ollama": ollama, "openai": OpenAICompatibleProvider(),
                   "chatgpt": ChatGPTProvider(), "claude": ClaudeProvider()})
service = ChatService(chats, gateway, ContextBuilder(Summarizer(gateway, chats), [WeatherEnricher()]))
tester, exporter = SwitchTest(chats, gateway), Exporter(chats)
rag_service = RagService(rag_repo, ollama, gateway, os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"))
evaluation_service = EvaluationService(eval_repo, gateway, rag_service)
importer = Importer(chats, [ChatGPTParser(), ClaudeParser()])
app = FastAPI()
app.mount("/assets", StaticFiles(directory=ROOT / "static" / "assets"), name="assets")

class NewModel(BaseModel):
    name: str
    model: str
    kind: str = "ollama"
    url: str = ""

class Ask(BaseModel):
    text: str
    model: str
    city: str = "Delhi"

class Test(BaseModel):
    model: str
    judge: str

class TextDocument(BaseModel):
    title: str
    text: str
    space_id: int

class RagSpaceConfig(BaseModel):
    name: str
    description: str = ""
    chunk_size: int = 1200
    chunk_overlap: int = 180
    top_k: int = 5
    min_similarity: float = 0.25
    embedding_model: str = "nomic-embed-text"
    answer_model: str = ""
    system_prompt: str = "Answer using only the supplied document excerpts. Cite factual claims with source markers. If evidence is insufficient, say what is missing instead of guessing."

class RagQuestion(BaseModel):
    question: str
    space_id: int
    model: str = ""

class EvaluationRequest(BaseModel):
    prompt: str
    reference: str
    models: list[str]
    judge: str
    evaluation_type: str = "chat"
    rag_space_id: int | None = None

@app.exception_handler(LookupError)
def missing(_, e): return JSONResponse({"detail": str(e)}, 404)

@app.exception_handler(RuntimeError)
def failed(_, e): return JSONResponse({"detail": str(e)}, 502)

@app.exception_handler(ValueError)
def invalid(_, e): return JSONResponse({"detail": str(e)}, 400)

def model_row(name):
    row = models.get(name)
    if not row: raise HTTPException(400, f"Unknown model: {name}")
    return row

@app.get("/")
def index(): return FileResponse(ROOT / "static" / "index.html")

@app.get("/api/status")
def status():
    try:
        db.run("SELECT 1")
        database = True
    except Exception:
        database = False
    return {"api": True, "database": database, "ollama": ollama.status(),
            "credentials": {"chatgpt": bool(os.getenv("OPENAI_API_KEY")),
                            "claude": bool(os.getenv("ANTHROPIC_API_KEY"))}}

@app.get("/api/models")
def list_models():
    for name in ollama.installed(): models.save(name, name, "ollama", "", replace=False)
    return models.all()

@app.post("/api/models")
def add_model(m: NewModel):
    if m.kind not in gateway.providers or not m.name.strip() or not m.model.strip() or (m.kind == "openai" and not m.url.strip()):
        raise HTTPException(400, "Name and model id are required; OpenAI-compatible also needs a URL")
    models.save(m.name.strip(), m.model.strip(), m.kind, m.url.strip())
    return {"ok": True}

@app.get("/api/rag/documents")
def list_rag_documents(space_id: int | None = None):
    spaces = rag_repo.spaces()
    if not spaces: return []
    return rag_repo.documents(space_id or spaces[0]["id"])

@app.get("/api/rag/spaces")
def list_rag_spaces(): return rag_repo.spaces()

def validate_rag_space(config):
    config = {**config, "name": config["name"].strip(), "embedding_model": config["embedding_model"].strip(),
              "system_prompt": config["system_prompt"].strip()}
    if not config["name"] or len(config["name"]) > 80:
        raise HTTPException(400, "RAG workspace name must contain 1 to 80 characters")
    if not 300 <= config["chunk_size"] <= 3000:
        raise HTTPException(400, "Chunk size must be between 300 and 3000 characters")
    if not 0 <= config["chunk_overlap"] < config["chunk_size"]:
        raise HTTPException(400, "Chunk overlap must be non-negative and smaller than chunk size")
    if not 1 <= config["top_k"] <= 10:
        raise HTTPException(400, "Top-k must be between 1 and 10")
    if not 0 <= config["min_similarity"] <= 1:
        raise HTTPException(400, "Minimum similarity must be between 0 and 1")
    if not config["embedding_model"] or not config["system_prompt"]:
        raise HTTPException(400, "Embedding model and answer instructions are required")
    if config["answer_model"] and not models.get(config["answer_model"]):
        raise HTTPException(400, "Select a registered answer model")
    return config

@app.post("/api/rag/spaces")
def create_rag_space(config: RagSpaceConfig):
    try:
        space_id = rag_repo.add_space(validate_rag_space(config.model_dump()))
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, "A RAG workspace with that name already exists") from e
    return rag_repo.space(space_id)

@app.put("/api/rag/spaces/{space_id}")
def update_rag_space(space_id: int, config: RagSpaceConfig):
    current = rag_repo.space(space_id)
    updated = validate_rag_space(config.model_dump())
    if updated["embedding_model"] != current["embedding_model"] and rag_repo.documents(space_id):
        raise HTTPException(409, "Remove and re-index this workspace's documents before changing its embedding model")
    try:
        rag_repo.update_space(space_id, updated)
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, "A RAG workspace with that name already exists") from e
    return rag_repo.space(space_id)

@app.delete("/api/rag/spaces/{space_id}")
def delete_rag_space(space_id: int):
    rag_repo.delete_space(space_id)
    return {"ok": True}

def save_rag_document(space_id, title, filename, pages):
    try:
        return rag_service.add_document(space_id, title, filename, pages)
    except ValueError:
        raise
    except Exception as e:
        raise RuntimeError(f"Could not embed document: {e}") from e

@app.post("/api/rag/documents/upload")
async def upload_rag_document(space_id: int = Form(...), file: UploadFile = File(...), title: str = ""):
    rag_repo.space(space_id)
    filename = Path(file.filename or "document.txt").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".txt", ".md", ".markdown"}:
        raise HTTPException(415, "Upload a PDF, TXT, or Markdown document")
    content = await file.read(15 * 1024 * 1024 + 1)
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(413, "Documents must be 15 MB or smaller")
    try:
        if suffix == ".pdf":
            reader = PdfReader(io.BytesIO(content))
            pages = [(index + 1, page.extract_text() or "") for index, page in enumerate(reader.pages)]
        else:
            pages = [(1, content.decode("utf-8-sig"))]
    except Exception as e:
        raise HTTPException(400, f"Could not read document: {e}") from e
    return save_rag_document(space_id, title or Path(filename).stem, filename, pages)

@app.post("/api/rag/documents/text")
def add_rag_text(document: TextDocument):
    if not document.text.strip(): raise HTTPException(400, "Paste some text to add")
    rag_repo.space(document.space_id)
    return save_rag_document(document.space_id, document.title or "Pasted text", "Pasted text", [(None, document.text)])

@app.delete("/api/rag/documents/{document_id}")
def delete_rag_document(document_id: int, space_id: int):
    rag_service.delete_document(space_id, document_id)
    return {"ok": True}

@app.get("/api/rag/queries")
def list_rag_queries(space_id: int | None = None):
    spaces = rag_repo.spaces()
    if not spaces: return []
    return rag_repo.queries(space_id or spaces[0]["id"])

@app.post("/api/rag/ask")
def ask_rag(question: RagQuestion):
    space = rag_repo.space(question.space_id)
    selected = question.model or space["answer_model"] or (models.all()[0]["name"] if models.all() else "")
    if not selected: raise HTTPException(400, "Add a model before asking your RAG workspace")
    return rag_service.ask(question.question, model_row(selected), question.space_id)

@app.post("/api/rag/scan")
def scan_rag(judge: str, space_id: int):
    return rag_service.scan_conflicts(model_row(judge), space_id)

@app.post("/api/evaluations")
def evaluate_models(request: EvaluationRequest):
    names = list(dict.fromkeys(request.models))
    if request.judge == "__peers__":
        candidates = [model_row(name) for name in names]
        judge = candidates
    else:
        judge = model_row(request.judge)
        candidates = [model_row(name) for name in names if name != request.judge]
    if request.evaluation_type == "rag":
        if request.rag_space_id is None: raise HTTPException(400, "Select a RAG workspace to evaluate")
        rag_repo.space(request.rag_space_id)
        return evaluation_service.run_rag(request.prompt, request.reference, candidates, judge, request.rag_space_id)
    if request.evaluation_type != "chat": raise HTTPException(400, "Evaluation type must be chat or rag")
    return evaluation_service.run(request.prompt, request.reference, candidates, judge)

@app.get("/api/evaluations")
def list_evaluations(): return eval_repo.history()

@app.get("/api/convos")
def list_convos(): return chats.list()

@app.post("/api/convos")
def new_convo(): return {"id": chats.create()}

@app.get("/api/convos/{cid}")
def get_convo(cid: int):
    runs = [{**r, "payload": json.loads(r["payload"])} for r in chats.runs(cid)]
    return {**chats.get(cid), "messages": chats.messages(cid), "runs": runs}

@app.post("/api/convos/{cid}/chat")
def chat(cid: int, ask: Ask): return {"reply": service.send(cid, model_row(ask.model), ask.text, ask.city)}

@app.post("/api/convos/{cid}/fork/{mid}")
def fork(cid: int, mid: int): return {"id": service.fork(cid, mid)}

@app.post("/api/convos/{cid}/switch-test")
def switch_test(cid: int, t: Test): return tester.run(cid, model_row(t.model), model_row(t.judge))

@app.post("/api/import")
def import_history(conversations: list[dict]): return importer.run(conversations)

@app.get("/api/export")
def export(fmt: str = "json", cid: int = 0):
    head = {"Content-Disposition": f'attachment; filename="onemind-{cid or "all"}.{"md" if fmt == "md" else "json"}"'}
    if fmt == "md": return PlainTextResponse(exporter.markdown(cid), headers=head)
    return JSONResponse(exporter.data(cid), headers=head)
