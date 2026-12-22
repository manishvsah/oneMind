import { useEffect, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { AlertTriangle, BookOpen, Check, FilePlus2, FileText, LoaderCircle, Search, ShieldAlert, Trash2, Upload, WandSparkles } from 'lucide-react';

async function request(url, options = {}) {
  const headers = options.body && !(options.body instanceof FormData)
    ? { 'Content-Type': 'application/json', ...options.headers }
    : options.headers;
  const response = await fetch(url, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || response.statusText || 'Request failed');
  return body;
}

export default function RagWorkspace({ models, status }) {
  const [documents, setDocuments] = useState([]);
  const [queries, setQueries] = useState([]);
  const [question, setQuestion] = useState('');
  const [model, setModel] = useState('');
  const [judge, setJudge] = useState('');
  const [textTitle, setTextTitle] = useState('');
  const [text, setText] = useState('');
  const [answer, setAnswer] = useState(null);
  const [scan, setScan] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    setModel((current) => models.some((item) => item.name === current) ? current : models[0]?.name || '');
    setJudge((current) => models.some((item) => item.name === current) ? current : models.find((item) => item.name !== model)?.name || models[0]?.name || '');
  }, [models]);

  async function refresh() {
    try {
      const [docs, history] = await Promise.all([request('/api/rag/documents'), request('/api/rag/queries')]);
      setDocuments(docs);
      setQueries(history);
      setError('');
    } catch (reason) {
      setError(reason.message);
    }
  }

  useEffect(() => { refresh(); }, []);

  async function uploadFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy('upload'); setError('');
    try {
      const form = new FormData();
      form.append('file', file);
      const title = file.name.replace(/\.[^.]+$/, '');
      form.append('title', title);
      await request('/api/rag/documents/upload', { method: 'POST', body: form });
      await refresh();
      setScan(null);
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(''); event.target.value = '';
    }
  }

  async function addText(event) {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy('text'); setError('');
    try {
      await request('/api/rag/documents/text', { method: 'POST', body: JSON.stringify({ title: textTitle || 'Pasted text', text }) });
      setText(''); setTextTitle(''); setScan(null);
      await refresh();
    } catch (reason) {
      setError(reason.message);
    } finally { setBusy(''); }
  }

  async function deleteDocument(documentId) {
    setBusy(`delete-${documentId}`); setError('');
    try {
      await request(`/api/rag/documents/${documentId}`, { method: 'DELETE' });
      setDocuments((current) => current.filter((item) => item.id !== documentId));
      setScan(null);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function ask(event) {
    event.preventDefault();
    if (!question.trim() || !model || !documents.length) return;
    setBusy('ask'); setError(''); setAnswer(null);
    try {
      const result = await request('/api/rag/ask', { method: 'POST', body: JSON.stringify({ question, model }) });
      setAnswer(result); setQueries((current) => [result, ...current]);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function scanPolicies() {
    if (!judge) return;
    setBusy('scan'); setError(''); setScan(null);
    try {
      setScan(await request(`/api/rag/scan?judge=${encodeURIComponent(judge)}`, { method: 'POST' }));
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  const chunkCount = documents.reduce((total, document) => total + document.chunks, 0);
  const embeddingReady = status?.ollama?.embedding_ready;

  return <div className="feature-workspace rag-workspace">
    <div className="feature-heading">
      <div><span className="eyebrow">PRIVATE KNOWLEDGE, GROUNDED ANSWERS</span><h2>Knowledge workspace</h2><p>Ask across your documents and see exactly which passages support the answer.</p></div>
      <div className="feature-stat"><BookOpen size={16} /><strong>{documents.length}</strong><span>documents</span><i /> <strong>{chunkCount}</strong><span>passages</span></div>
    </div>

    {!embeddingReady && <div className="setup-notice"><AlertTriangle size={17} /><div><strong>Local embedding model needed</strong><span>In a terminal, run <code>ollama pull {status?.ollama?.embedding_model || 'nomic-embed-text'}</code>, then refresh this page.</span></div></div>}
    {error && <div className="feature-error" role="alert"><AlertTriangle size={16} /><span>{error}</span></div>}

    <div className="rag-grid">
      <section className="feature-panel knowledge-panel">
        <div className="panel-heading"><div className="panel-icon"><BookOpen size={17} /></div><div><h3>Knowledge library</h3><p>PDF, TXT, Markdown, or paste text</p></div></div>
        <label className={`upload-dropzone ${busy === 'upload' ? 'is-busy' : ''}`}>
          <input type="file" accept=".pdf,.txt,.md,.markdown,application/pdf,text/plain,text/markdown" onChange={uploadFile} disabled={Boolean(busy) || !embeddingReady} />
          {busy === 'upload' ? <LoaderCircle className="spin" size={21} /> : <Upload size={20} />}
          <strong>{busy === 'upload' ? 'Indexing document…' : 'Choose a document'}</strong>
          <span>Up to 15 MB · text is embedded locally</span>
        </label>
        <details className="paste-details">
          <summary><FilePlus2 size={15} /> Paste text instead</summary>
          <form onSubmit={addText} className="paste-form">
            <input value={textTitle} onChange={(event) => setTextTitle(event.target.value)} placeholder="Document title" aria-label="Pasted document title" />
            <textarea value={text} onChange={(event) => setText(event.target.value)} placeholder="Paste policy, SOP, or other reference text…" aria-label="Document text" rows={5} />
            <button type="submit" className="feature-primary" disabled={Boolean(busy) || !embeddingReady || !text.trim()}>{busy === 'text' ? 'Indexing…' : 'Add to library'}</button>
          </form>
        </details>
        <div className="document-list-heading"><span>INDEXED DOCUMENTS</span><span>{documents.length}</span></div>
        {documents.length ? <div className="document-list">{documents.map((document) => <article className="document-row" key={document.id}>
          <div className="document-icon"><FileText size={16} /></div>
          <div className="document-info"><strong>{document.title}</strong><span>{document.filename} · {document.chunks} passages</span></div>
          <button className="small-icon-button" onClick={() => deleteDocument(document.id)} disabled={Boolean(busy)} title="Remove document" aria-label={`Remove ${document.title}`}><Trash2 size={15} /></button>
        </article>)}</div> : <p className="feature-empty">Add a reference document to start a searchable local knowledge base.</p>}
      </section>

      <section className="feature-panel ask-panel">
        <div className="panel-heading"><div className="panel-icon"><WandSparkles size={17} /></div><div><h3>Ask your documents</h3><p>Answers include passage-level source citations.</p></div></div>
        <form className="rag-question-form" onSubmit={ask}>
          <textarea value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="What does our policy say about…" aria-label="Question for the knowledge base" rows={3} />
          <div className="rag-form-bottom"><label>Answer with<select value={model} onChange={(event) => setModel(event.target.value)} disabled={!models.length}>{models.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label><button className="feature-primary" type="submit" disabled={Boolean(busy) || !documents.length || !question.trim() || !model}>{busy === 'ask' ? 'Searching…' : <><Search size={15} /> Ask sources</>}</button></div>
        </form>
        {answer && <div className="rag-answer"><div className="rag-answer-heading"><strong>{answer.model}</strong><span>{(answer.ms / 1000).toFixed(1)}s · {answer.sources.length} sources</span></div><div className="prose"><Markdown remarkPlugins={[remarkGfm]}>{answer.answer}</Markdown></div><div className="citation-list"><h4>Sources</h4>{answer.sources.map((source) => <details className="citation-card" key={source.citation}><summary><span className="citation-badge">{source.citation}</span><strong>{source.title}</strong><span>{source.page ? `p. ${source.page} · ` : ''}{Math.round(source.score * 100)}% match</span></summary><p>{source.text}</p></details>)}</div></div>}
        {!answer && !documents.length && <div className="feature-empty ask-empty"><Search size={18} /><span>Questions are answered using your indexed source passages.</span></div>}
        {queries.length > 0 && <details className="recent-queries"><summary>Recent questions <span>{queries.length}</span></summary><div>{queries.slice(0, 5).map((query, index) => <button key={query.id || `${query.question}-${index}`} onClick={() => { setQuestion(query.question); setAnswer({ answer: query.answer, model: query.model, sources: query.sources || [], ms: query.ms }); }}>{query.question}</button>)}</div></details>}
      </section>

      <section className="feature-panel drift-panel">
        <div className="panel-heading"><div className="panel-icon drift-icon"><ShieldAlert size={17} /></div><div><h3>Policy Drift Scanner</h3><p>Find similar clauses across documents that may contradict each other.</p></div></div>
        <div className="drift-controls"><label>Review with<select value={judge} onChange={(event) => setJudge(event.target.value)} disabled={!models.length}>{models.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label><button className="feature-secondary" onClick={scanPolicies} disabled={Boolean(busy) || documents.length < 2 || !judge}>{busy === 'scan' ? 'Scanning…' : <><ShieldAlert size={15} /> Scan for conflicts</>}</button></div>
        {documents.length < 2 && <p className="drift-hint">Add at least two documents to compare policy clauses across versions or teams.</p>}
        {scan && <div className="scan-results"><div className="scan-summary"><Check size={16} /> Checked {scan.checked_pairs} highly similar passage pairs{scan.truncated ? ' (most recent 240 passages)' : ''} · {scan.conflicts.length} potential conflicts</div>{scan.conflicts.length ? scan.conflicts.map((item, index) => <article className="conflict-card" key={`${item.a.filename}-${item.b.filename}-${index}`}><div className={`severity ${item.severity}`}>{item.severity} potential conflict</div><p>{item.reason}</p><div className="conflict-source"><strong>{item.a.title}{item.a.page ? ` · p. ${item.a.page}` : ''}</strong><span>{item.a.text}</span></div><div className="conflict-source"><strong>{item.b.title}{item.b.page ? ` · p. ${item.b.page}` : ''}</strong><span>{item.b.text}</span></div></article>) : <p className="feature-empty">No likely contradictions found in the passages scanned. This is a review aid, not a guarantee.</p>}</div>}
      </section>
    </div>
  </div>;
}