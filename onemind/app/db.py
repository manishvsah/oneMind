"""Persistence only. No business rules here."""
import json, sqlite3, time

SCHEMA = """
CREATE TABLE IF NOT EXISTS models(name TEXT PRIMARY KEY, model TEXT, kind TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS convos(id INTEGER PRIMARY KEY, title TEXT, created REAL, summary TEXT DEFAULT '', upto INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, convo INTEGER, role TEXT, content TEXT, model TEXT, created REAL);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, convo INTEGER, model TEXT, reason TEXT, payload TEXT, ms INTEGER, in_tok INTEGER, out_tok INTEGER, error TEXT, created REAL);
CREATE TABLE IF NOT EXISTS imports(source TEXT PRIMARY KEY, convo INTEGER);
CREATE TABLE IF NOT EXISTS rag_documents(id INTEGER PRIMARY KEY, title TEXT NOT NULL, filename TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rag_chunks(id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, ordinal INTEGER NOT NULL, page INTEGER, content TEXT NOT NULL, embedding TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rag_chunks_document ON rag_chunks(document_id, ordinal);
CREATE TABLE IF NOT EXISTS rag_queries(id INTEGER PRIMARY KEY, question TEXT NOT NULL, model TEXT NOT NULL, answer TEXT NOT NULL, sources TEXT NOT NULL, ms INTEGER NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS eval_runs(id INTEGER PRIMARY KEY, prompt TEXT NOT NULL, reference TEXT NOT NULL, judge_model TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS eval_results(id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, model TEXT NOT NULL, answer TEXT NOT NULL, score REAL, correctness REAL, relevance REAL, completeness REAL, instruction_following REAL, reasoning TEXT NOT NULL, error TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS eval_results_run ON eval_results(run_id, id);
"""

class Database:
    def __init__(self, path):
        self.path = path
        con = sqlite3.connect(path); con.executescript(SCHEMA)
        columns = {row[1] for row in con.execute("PRAGMA table_info(eval_results)")}
        if "instruction_following" not in columns:
            con.execute("ALTER TABLE eval_results ADD COLUMN instruction_following REAL")
        con.close()

    def run(self, sql, args=()):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        with con:
            cur = con.execute(sql, args)
            out = [dict(r) for r in cur.fetchall()] if cur.description else cur.lastrowid
        con.close()
        return out

class ModelRepo:
    def __init__(self, db): self.db = db
    def all(self): return self.db.run("SELECT * FROM models ORDER BY name")
    def get(self, name):
        rows = self.db.run("SELECT * FROM models WHERE name=?", (name,))
        return rows[0] if rows else None
    def save(self, name, model, kind, url, replace=True):
        verb = "REPLACE" if replace else "IGNORE"
        self.db.run(f"INSERT OR {verb} INTO models VALUES(?,?,?,?)", (name, model, kind, url))

class ChatRepo:
    def __init__(self, db): self.db = db
    def list(self): return self.db.run("SELECT * FROM convos ORDER BY id DESC")
    def get(self, cid):
        rows = self.db.run("SELECT * FROM convos WHERE id=?", (cid,))
        if not rows: raise LookupError("Conversation not found")
        return rows[0]
    def create(self, title="New conversation"):
        return self.db.run("INSERT INTO convos(title,created) VALUES(?,?)", (title, time.time()))
    def rename(self, cid, title): self.db.run("UPDATE convos SET title=? WHERE id=?", (title, cid))
    def set_summary(self, cid, summary, upto):
        self.db.run("UPDATE convos SET summary=?, upto=? WHERE id=?", (summary, upto, cid))
    def messages(self, cid): return self.db.run("SELECT * FROM messages WHERE convo=? ORDER BY id", (cid,))
    def add_message(self, cid, role, content, model):
        self.db.run("INSERT INTO messages(convo,role,content,model,created) VALUES(?,?,?,?,?)", (cid, role, content, model, time.time()))
    def runs(self, cid): return self.db.run("SELECT * FROM runs WHERE convo=? ORDER BY id DESC", (cid,))
    def add_run(self, *values):
        self.db.run("INSERT INTO runs(convo,model,reason,payload,ms,in_tok,out_tok,error,created) VALUES(?,?,?,?,?,?,?,?,?)", (*values, time.time()))
    def imported(self, source):
        rows = self.db.run("SELECT i.convo FROM imports i JOIN convos c ON c.id=i.convo WHERE source=?", (source,))
        return rows[0]["convo"] if rows else None
    def mark_imported(self, source, cid): self.db.run("INSERT OR REPLACE INTO imports VALUES(?,?)", (source, cid))

class RagRepo:
    def __init__(self, db): self.db = db
    def documents(self):
        return self.db.run("SELECT d.*, COUNT(c.id) AS chunks FROM rag_documents d LEFT JOIN rag_chunks c ON c.document_id=d.id GROUP BY d.id ORDER BY d.created DESC")
    def add_document(self, title, filename):
        return self.db.run("INSERT INTO rag_documents(title,filename,created) VALUES(?,?,?)", (title, filename, time.time()))
    def add_chunks(self, document_id, chunks):
        for ordinal, chunk in enumerate(chunks):
            self.db.run("INSERT INTO rag_chunks(document_id,ordinal,page,content,embedding) VALUES(?,?,?,?,?)",
                        (document_id, ordinal, chunk["page"], chunk["content"], chunk["embedding"]))
    def chunks(self):
        return self.db.run("SELECT c.*, d.title, d.filename FROM rag_chunks c JOIN rag_documents d ON d.id=c.document_id ORDER BY c.id")
    def delete_document(self, document_id):
        self.db.run("DELETE FROM rag_chunks WHERE document_id=?", (document_id,))
        self.db.run("DELETE FROM rag_documents WHERE id=?", (document_id,))
    def save_query(self, question, model, answer, sources, ms):
        return self.db.run("INSERT INTO rag_queries(question,model,answer,sources,ms,created) VALUES(?,?,?,?,?,?)",
                           (question, model, answer, sources, ms, time.time()))
    def queries(self):
        rows = self.db.run("SELECT * FROM rag_queries ORDER BY id DESC LIMIT 50")
        for row in rows: row["sources"] = json.loads(row["sources"])
        return rows

class EvaluationRepo:
    def __init__(self, db): self.db = db
    def create_run(self, prompt, reference, judge_model):
        return self.db.run("INSERT INTO eval_runs(prompt,reference,judge_model,created) VALUES(?,?,?,?)",
                           (prompt, reference, judge_model, time.time()))
    def add_result(self, run_id, model, answer, score, correctness, relevance, completeness, instruction_following, reasoning, error):
        return self.db.run("INSERT INTO eval_results(run_id,model,answer,score,correctness,relevance,completeness,instruction_following,reasoning,error) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (run_id, model, answer, score, correctness, relevance, completeness, instruction_following, reasoning, error))
    def history(self):
        runs = self.db.run("SELECT * FROM eval_runs ORDER BY id DESC LIMIT 20")
        for run in runs:
            run["results"] = self.db.run("SELECT * FROM eval_results WHERE run_id=? ORDER BY id", (run["id"],))
        return runs
