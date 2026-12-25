"""Persistence only. No business rules here."""
import json, sqlite3, time

SCHEMA = """
CREATE TABLE IF NOT EXISTS models(name TEXT PRIMARY KEY, model TEXT, kind TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS convos(id INTEGER PRIMARY KEY, title TEXT, created REAL, summary TEXT DEFAULT '', upto INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, convo INTEGER, role TEXT, content TEXT, model TEXT, created REAL);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, convo INTEGER, model TEXT, reason TEXT, payload TEXT, ms INTEGER, in_tok INTEGER, out_tok INTEGER, error TEXT, created REAL);
CREATE TABLE IF NOT EXISTS imports(source TEXT PRIMARY KEY, convo INTEGER);
CREATE TABLE IF NOT EXISTS rag_spaces(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT NOT NULL DEFAULT '', chunk_size INTEGER NOT NULL DEFAULT 1200, chunk_overlap INTEGER NOT NULL DEFAULT 180, top_k INTEGER NOT NULL DEFAULT 5, min_similarity REAL NOT NULL DEFAULT 0.25, embedding_model TEXT NOT NULL DEFAULT 'nomic-embed-text', answer_model TEXT NOT NULL DEFAULT '', system_prompt TEXT NOT NULL DEFAULT 'Answer using only the supplied document excerpts. Cite factual claims with source markers. If evidence is insufficient, say what is missing instead of guessing.', created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rag_documents(id INTEGER PRIMARY KEY, rag_space_id INTEGER, title TEXT NOT NULL, filename TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS rag_chunks(id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, ordinal INTEGER NOT NULL, page INTEGER, content TEXT NOT NULL, embedding TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rag_chunks_document ON rag_chunks(document_id, ordinal);
CREATE TABLE IF NOT EXISTS rag_queries(id INTEGER PRIMARY KEY, rag_space_id INTEGER, question TEXT NOT NULL, model TEXT NOT NULL, answer TEXT NOT NULL, sources TEXT NOT NULL, ms INTEGER NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS eval_runs(id INTEGER PRIMARY KEY, prompt TEXT NOT NULL, reference TEXT NOT NULL, judge_model TEXT NOT NULL, evaluation_type TEXT NOT NULL DEFAULT 'chat', rag_space_id INTEGER, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS eval_results(id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, model TEXT NOT NULL, answer TEXT NOT NULL, score REAL, correctness REAL, relevance REAL, completeness REAL, instruction_following REAL, groundedness REAL, sources TEXT NOT NULL DEFAULT '[]', reasoning TEXT NOT NULL, error TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS eval_results_run ON eval_results(run_id, id);
CREATE TABLE IF NOT EXISTS app_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

class Database:
    def __init__(self, path):
        self.path = path
        con = sqlite3.connect(path); con.executescript(SCHEMA)
        migrations = {
            "rag_documents": {"rag_space_id": "INTEGER"},
            "rag_queries": {"rag_space_id": "INTEGER"},
            "eval_runs": {"evaluation_type": "TEXT NOT NULL DEFAULT 'chat'", "rag_space_id": "INTEGER"},
            "eval_results": {"instruction_following": "REAL", "groundedness": "REAL",
                             "sources": "TEXT NOT NULL DEFAULT '[]'"},
        }
        for table, columns in migrations.items():
            existing = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
            for name, declaration in columns.items():
                if name not in existing:
                    con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
        seeded = con.execute("SELECT value FROM app_meta WHERE key='rag_spaces_seeded'").fetchone()
        if not seeded:
            spaces = con.execute("SELECT id FROM rag_spaces ORDER BY id").fetchall()
            if not spaces:
                now = time.time()
                con.execute("INSERT INTO rag_spaces(name,created,updated) VALUES(?,?,?)",
                            ("General Knowledge", now, now))
                spaces = con.execute("SELECT id FROM rag_spaces ORDER BY id").fetchall()
            default_space = spaces[0][0]
            con.execute("UPDATE rag_documents SET rag_space_id=? WHERE rag_space_id IS NULL", (default_space,))
            con.execute("UPDATE rag_queries SET rag_space_id=? WHERE rag_space_id IS NULL", (default_space,))
            con.execute("INSERT INTO app_meta(key,value) VALUES('rag_spaces_seeded','1')")
        con.commit()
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
    def spaces(self): return self.db.run("SELECT * FROM rag_spaces ORDER BY created,id")
    def space(self, space_id):
        rows = self.db.run("SELECT * FROM rag_spaces WHERE id=?", (space_id,))
        if not rows: raise LookupError("RAG workspace not found")
        return rows[0]
    def add_space(self, config):
        now = time.time()
        return self.db.run("INSERT INTO rag_spaces(name,description,chunk_size,chunk_overlap,top_k,min_similarity,embedding_model,answer_model,system_prompt,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (config["name"], config.get("description", ""), config.get("chunk_size", 1200),
                            config.get("chunk_overlap", 180), config.get("top_k", 5), config.get("min_similarity", 0.25),
                            config.get("embedding_model", "nomic-embed-text"), config.get("answer_model", ""),
                            config.get("system_prompt", ""), now, now))
    def update_space(self, space_id, config):
        self.db.run("UPDATE rag_spaces SET name=?,description=?,chunk_size=?,chunk_overlap=?,top_k=?,min_similarity=?,embedding_model=?,answer_model=?,system_prompt=?,updated=? WHERE id=?",
                    (config["name"], config.get("description", ""), config["chunk_size"], config["chunk_overlap"],
                     config["top_k"], config["min_similarity"], config["embedding_model"], config.get("answer_model", ""),
                     config["system_prompt"], time.time(), space_id))
    def documents(self, space_id):
        return self.db.run("SELECT d.*, COUNT(c.id) AS chunks FROM rag_documents d LEFT JOIN rag_chunks c ON c.document_id=d.id WHERE d.rag_space_id=? GROUP BY d.id ORDER BY d.created DESC", (space_id,))
    def add_document(self, space_id, title, filename):
        return self.db.run("INSERT INTO rag_documents(rag_space_id,title,filename,created) VALUES(?,?,?,?)", (space_id, title, filename, time.time()))
    def add_chunks(self, document_id, chunks):
        for ordinal, chunk in enumerate(chunks):
            self.db.run("INSERT INTO rag_chunks(document_id,ordinal,page,content,embedding) VALUES(?,?,?,?,?)",
                        (document_id, ordinal, chunk["page"], chunk["content"], chunk["embedding"]))
    def chunks(self, space_id):
        return self.db.run("SELECT c.*, d.rag_space_id, d.title, d.filename FROM rag_chunks c JOIN rag_documents d ON d.id=c.document_id WHERE d.rag_space_id=? ORDER BY c.id", (space_id,))
    def delete_document(self, space_id, document_id):
        self.db.run("DELETE FROM rag_chunks WHERE document_id=? AND document_id IN (SELECT id FROM rag_documents WHERE rag_space_id=?)", (document_id, space_id))
        self.db.run("DELETE FROM rag_documents WHERE id=? AND rag_space_id=?", (document_id, space_id))
    def delete_space(self, space_id):
        con = sqlite3.connect(self.db.path, timeout=30)
        try:
            with con:
                exists = con.execute("SELECT 1 FROM rag_spaces WHERE id=?", (space_id,)).fetchone()
                if not exists: raise LookupError("RAG workspace not found")
                con.execute("DELETE FROM eval_results WHERE run_id IN (SELECT id FROM eval_runs WHERE rag_space_id=?)", (space_id,))
                con.execute("DELETE FROM eval_runs WHERE rag_space_id=?", (space_id,))
                con.execute("DELETE FROM rag_queries WHERE rag_space_id=?", (space_id,))
                con.execute("DELETE FROM rag_chunks WHERE document_id IN (SELECT id FROM rag_documents WHERE rag_space_id=?)", (space_id,))
                con.execute("DELETE FROM rag_documents WHERE rag_space_id=?", (space_id,))
                con.execute("DELETE FROM rag_spaces WHERE id=?", (space_id,))
        finally:
            con.close()
    def save_query(self, space_id, question, model, answer, sources, ms):
        return self.db.run("INSERT INTO rag_queries(rag_space_id,question,model,answer,sources,ms,created) VALUES(?,?,?,?,?,?,?)",
                           (space_id, question, model, answer, sources, ms, time.time()))
    def queries(self, space_id):
        rows = self.db.run("SELECT * FROM rag_queries WHERE rag_space_id=? ORDER BY id DESC LIMIT 50", (space_id,))
        for row in rows: row["sources"] = json.loads(row["sources"])
        return rows

class EvaluationRepo:
    def __init__(self, db): self.db = db
    def create_run(self, prompt, reference, judge_model, evaluation_type="chat", rag_space_id=None):
        return self.db.run("INSERT INTO eval_runs(prompt,reference,judge_model,evaluation_type,rag_space_id,created) VALUES(?,?,?,?,?,?)",
                           (prompt, reference, judge_model, evaluation_type, rag_space_id, time.time()))
    def add_result(self, run_id, model, answer, score, correctness, relevance, completeness, instruction_following, groundedness, sources, reasoning, error):
        return self.db.run("INSERT INTO eval_results(run_id,model,answer,score,correctness,relevance,completeness,instruction_following,groundedness,sources,reasoning,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (run_id, model, answer, score, correctness, relevance, completeness, instruction_following, groundedness, sources, reasoning, error))
    def history(self):
        runs = self.db.run("SELECT * FROM eval_runs ORDER BY id DESC LIMIT 20")
        for run in runs:
            run["results"] = self.db.run("SELECT * FROM eval_results WHERE run_id=? ORDER BY id", (run["id"],))
            for result in run["results"]: result["sources"] = json.loads(result.get("sources") or "[]")
            if run.get("rag_space_id") is not None:
                spaces = self.db.run("SELECT name FROM rag_spaces WHERE id=?", (run["rag_space_id"],))
                run["rag_space_name"] = spaces[0]["name"] if spaces else "Deleted RAG workspace"
        return runs
