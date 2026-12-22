"""Wiring and HTTP routes."""
import json, os
import io
from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile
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
evaluation_service = EvaluationService(eval_repo, gateway)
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

class RagQuestion(BaseModel):
    question: str
    model: str

class EvaluationRequest(BaseModel):
    prompt: str
    reference: str
    models: list[str]
    judge: str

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
def list_rag_documents(): return rag_repo.documents()

def save_rag_document(title, filename, pages):
    try:
        return rag_service.add_document(title, filename, pages)
    except ValueError:
        raise
    except Exception as e:
        raise RuntimeError(f"Could not embed document: {e}") from e

@app.post("/api/rag/documents/upload")
async def upload_rag_document(file: UploadFile = File(...), title: str = ""):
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
    return save_rag_document(title or Path(filename).stem, filename, pages)

@app.post("/api/rag/documents/text")
def add_rag_text(document: TextDocument):
    if not document.text.strip(): raise HTTPException(400, "Paste some text to add")
    return save_rag_document(document.title or "Pasted text", "Pasted text", [(None, document.text)])

@app.delete("/api/rag/documents/{document_id}")
def delete_rag_document(document_id: int):
    rag_service.delete_document(document_id)
    return {"ok": True}

@app.get("/api/rag/queries")
def list_rag_queries(): return rag_repo.queries()

@app.post("/api/rag/ask")
def ask_rag(question: RagQuestion):
    return rag_service.ask(question.question, model_row(question.model))

@app.post("/api/rag/scan")
def scan_rag(judge: str):
    return rag_service.scan_conflicts(model_row(judge))

@app.post("/api/evaluations")
def evaluate_models(request: EvaluationRequest):
    names = list(dict.fromkeys(request.models))
    if request.judge == "__peers__":
        candidates = [model_row(name) for name in names]
        judge = candidates
    else:
        judge = model_row(request.judge)
        candidates = [model_row(name) for name in names if name != request.judge]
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
