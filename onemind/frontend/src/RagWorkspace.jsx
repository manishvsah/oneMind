import { useEffect, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { AlertTriangle, BookOpen, Check, ChevronDown, FilePlus2, FileText, LoaderCircle, Plus, Search, Settings2, ShieldAlert, Trash2, Upload, WandSparkles } from 'lucide-react';

async function request(url, options = {}) {
  const headers = options.body && !(options.body instanceof FormData)
    ? { 'Content-Type': 'application/json', ...options.headers }
    : options.headers;
  const response = await fetch(url, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || response.statusText || 'Request failed');
  return body;
}

const DEFAULT_PROMPT = 'Answer using only the supplied document excerpts. Cite factual claims with source markers. If evidence is insufficient, say what is missing instead of guessing.';

function makeConfig(name, model, embeddingModel) {
  return { name, description: '', chunk_size: 1200, chunk_overlap: 180, top_k: 5,
    min_similarity: 0.25, embedding_model: embeddingModel || 'nomic-embed-text',
    answer_model: model || '', system_prompt: DEFAULT_PROMPT };
}

function toDraft(space) {
  const { name, description, chunk_size, chunk_overlap, top_k, min_similarity,
    embedding_model, answer_model, system_prompt } = space;
  return { name, description, chunk_size, chunk_overlap, top_k, min_similarity,
    embedding_model, answer_model, system_prompt };
}

export default function RagWorkspace({ models, status }) {
  const [spaces, setSpaces] = useState([]);
  const [spaceId, setSpaceId] = useState(null);
  const [config, setConfig] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [queries, setQueries] = useState([]);
  const [question, setQuestion] = useState('');
  const [judge, setJudge] = useState('');
  const [textTitle, setTextTitle] = useState('');
  const [text, setText] = useState('');
  const [answer, setAnswer] = useState(null);
  const [scan, setScan] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const activeSpace = spaces.find((space) => space.id === spaceId);
  const embeddingReady = status?.ollama?.embedding_ready;
  const chunkCount = documents.reduce((total, item) => total + item.chunks, 0);
  const dirty = activeSpace && config && JSON.stringify(toDraft(activeSpace)) !== JSON.stringify(config);

  useEffect(() => {
    setJudge((current) => models.some((item) => item.name === current) ? current
      : models.find((item) => item.name !== config?.answer_model)?.name || models[0]?.name || '');
  }, [models, config?.answer_model]);

  useEffect(() => {
    let active = true;
    request('/api/rag/spaces').then((rows) => {
      if (!active) return;
      setSpaces(rows);
      if (rows[0]) { setSpaceId(rows[0].id); setConfig(toDraft(rows[0])); }
    }).catch((reason) => setError(reason.message));
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!spaceId) return;
    let active = true;
    Promise.all([request(`/api/rag/documents?space_id=${spaceId}`), request(`/api/rag/queries?space_id=${spaceId}`)])
      .then(([docs, history]) => { if (active) { setDocuments(docs); setQueries(history); } })
      .catch((reason) => active && setError(reason.message));
    return () => { active = false; };
  }, [spaceId]);

  function chooseSpace(space) {
    setSpaceId(space.id); setConfig(toDraft(space)); setAnswer(null); setScan(null); setError('');
  }

  function changeConfig(key, value) { setConfig((current) => ({ ...current, [key]: value })); }

  async function refreshCurrent() {
    const [docs, history] = await Promise.all([
      request(`/api/rag/documents?space_id=${spaceId}`), request(`/api/rag/queries?space_id=${spaceId}`),
    ]);
    setDocuments(docs); setQueries(history);
  }

  async function createSpace() {
    setBusy('space'); setError('');
    try {
      const created = await request('/api/rag/spaces', { method: 'POST', body: JSON.stringify(
        makeConfig(`Knowledge Base ${spaces.length + 1}`, models[0]?.name, status?.ollama?.embedding_model)) });
      setSpaces((current) => [...current, created]); chooseSpace(created);
      setDocuments([]); setQueries([]); setSettingsOpen(true);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function saveConfig(event) {
    event.preventDefault(); if (!spaceId || !config) return;
    setBusy('save'); setError('');
    try {
      const saved = await request(`/api/rag/spaces/${spaceId}`, { method: 'PUT', body: JSON.stringify(config) });
      setSpaces((current) => current.map((item) => item.id === saved.id ? saved : item));
      setConfig(toDraft(saved));
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function uploadFile(event) {
    const file = event.target.files?.[0]; if (!file || !spaceId) return;
    setBusy('upload'); setError('');
    try {
      const form = new FormData(); form.append('file', file); form.append('space_id', String(spaceId));
      form.append('title', file.name.replace(/\.[^.]+$/, ''));
      await request('/api/rag/documents/upload', { method: 'POST', body: form });
      await refreshCurrent(); setScan(null);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); event.target.value = ''; }
  }

  async function addText(event) {
    event.preventDefault(); if (!text.trim() || !spaceId) return;
    setBusy('text'); setError('');
    try {
      await request('/api/rag/documents/text', { method: 'POST', body: JSON.stringify({ space_id: spaceId, title: textTitle || 'Pasted text', text }) });
      setText(''); setTextTitle(''); setScan(null); await refreshCurrent();
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function deleteDocument(documentId) {
    setBusy(`delete-${documentId}`); setError('');
    try {
      await request(`/api/rag/documents/${documentId}?space_id=${spaceId}`, { method: 'DELETE' });
      setDocuments((current) => current.filter((item) => item.id !== documentId)); setScan(null);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function deleteSpace() {
    if (!activeSpace || busy) return;
    const confirmed = window.confirm(
      `Delete "${activeSpace.name}" permanently? This also deletes its documents, indexed passages, question history, and RAG evaluation results.`,
    );
    if (!confirmed) return;
    setBusy('delete-space'); setError('');
    try {
      await request(`/api/rag/spaces/${spaceId}`, { method: 'DELETE' });
      const remaining = spaces.filter((space) => space.id !== spaceId);
      setSpaces(remaining); setAnswer(null); setScan(null); setQuestion('');
      if (remaining.length) {
        setSpaceId(remaining[0].id); setConfig(toDraft(remaining[0]));
      } else {
        setSpaceId(null); setConfig(null); setDocuments([]); setQueries([]);
      }
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function ask(event) {
    event.preventDefault();
    const model = config?.answer_model || models[0]?.name;
    if (!question.trim() || !model || !documents.length || dirty) return;
    setBusy('ask'); setError(''); setAnswer(null);
    try {
      setAnswer(await request('/api/rag/ask', { method: 'POST', body: JSON.stringify({ question, model, space_id: spaceId }) }));
      await refreshCurrent();
    } catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  async function scanPolicies() {
    if (!judge || !spaceId || dirty) return;
    setBusy('scan'); setError(''); setScan(null);
    try { setScan(await request(`/api/rag/scan?judge=${encodeURIComponent(judge)}&space_id=${spaceId}`, { method: 'POST' })); }
    catch (reason) { setError(reason.message); }
    finally { setBusy(''); }
  }

  return <div className="feature-workspace rag-workspace">
    <div className="feature-heading"><div><span className="eyebrow">PRIVATE KNOWLEDGE, GROUNDED ANSWERS</span><h2>RAG workspaces</h2><p>Configure separate knowledge systems, index sources, and evaluate grounded answers.</p></div><div className="feature-stat"><BookOpen size={16} /><strong>{spaces.length}</strong><span>systems</span><i /><strong>{chunkCount}</strong><span>passages</span></div></div>
    {!embeddingReady && <div className="setup-notice"><AlertTriangle size={17} /><div><strong>Local embedding model needed</strong><span>Run <code>ollama pull {status?.ollama?.embedding_model || 'nomic-embed-text'}</code>, then refresh.</span></div></div>}
    {error && <div className="feature-error" role="alert"><AlertTriangle size={16} /><span>{error}</span></div>}

    <div className="rag-workspace-layout">
      <aside className="rag-space-rail"><div className="rag-space-rail-heading"><div><span className="eyebrow">YOUR KNOWLEDGE</span><h3>RAG systems</h3></div><button className="small-icon-button" onClick={createSpace} disabled={Boolean(busy)} title="Create a RAG system" aria-label="Create a RAG system"><Plus size={17} /></button></div><button className="feature-primary new-rag-button" onClick={createSpace} disabled={Boolean(busy)}><Plus size={15} /> New RAG system</button><div className="rag-space-list">{spaces.map((space) => <button key={space.id} className={`rag-space-item ${space.id === spaceId ? 'selected' : ''}`} onClick={() => chooseSpace(space)}><BookOpen size={15} /><span><strong>{space.name}</strong><small>{space.description || 'Document knowledge base'}</small></span><ChevronDown size={14} /></button>)}</div><p className="rag-rail-note">Documents, settings, and question history are isolated per system.</p></aside>

      <div className="rag-workspace-main">{!activeSpace || !config ? <div className="feature-empty">Create a RAG system to begin.</div> : <>
        <section className="feature-panel rag-settings-panel"><div className="rag-settings-head"><button type="button" className="rag-settings-toggle" onClick={() => setSettingsOpen((open) => !open)} aria-expanded={settingsOpen}><span className="panel-icon"><Settings2 size={17} /></span><span className="rag-settings-title"><strong>{activeSpace.name}</strong><small>{activeSpace.description || 'RAG configuration'}{dirty ? ' · unsaved changes' : ''}</small></span><span className="settings-toggle-label">{settingsOpen ? 'Hide settings' : 'Edit settings'}</span><ChevronDown size={16} className={settingsOpen ? 'chevron-up' : ''} /></button><button type="button" className="rag-delete-button" onClick={deleteSpace} disabled={Boolean(busy)} aria-label={`Delete ${activeSpace.name}`}><Trash2 size={14} /><span>Delete</span></button></div>
          {settingsOpen && <form className="rag-config-form" onSubmit={saveConfig}><div className="rag-config-grid">
            <label>Workspace name<input value={config.name} onChange={(event) => changeConfig('name', event.target.value)} maxLength={80} required /></label>
            <label>Description<input value={config.description} onChange={(event) => changeConfig('description', event.target.value)} placeholder="What knowledge belongs here?" /></label>
            <label>Embedding model<input value={config.embedding_model} onChange={(event) => changeConfig('embedding_model', event.target.value)} required /><small>Ollama model. Existing documents must be re-indexed before changing this.</small></label>
            <label>Default answer model<select value={config.answer_model} onChange={(event) => changeConfig('answer_model', event.target.value)}><option value="">Use first available model</option>{models.map((model) => <option value={model.name} key={model.name}>{model.name}</option>)}</select></label>
            <label>Chunk size<input type="number" min="300" max="3000" value={config.chunk_size} onChange={(event) => changeConfig('chunk_size', Number(event.target.value))} /><small>Characters per passage; applies to new files.</small></label>
            <label>Chunk overlap<input type="number" min="0" max={Math.max(0, config.chunk_size - 1)} value={config.chunk_overlap} onChange={(event) => changeConfig('chunk_overlap', Number(event.target.value))} /><small>Characters shared between adjacent passages.</small></label>
            <label>Retrieved passages (top-k)<input type="number" min="1" max="10" value={config.top_k} onChange={(event) => changeConfig('top_k', Number(event.target.value))} /></label>
            <label>Minimum similarity<input type="number" min="0" max="1" step="0.05" value={config.min_similarity} onChange={(event) => changeConfig('min_similarity', Number(event.target.value))} /><small>Lower-scoring passages are excluded.</small></label>
          </div><label className="rag-system-prompt">Answer instructions<textarea rows={3} value={config.system_prompt} onChange={(event) => changeConfig('system_prompt', event.target.value)} required /></label><div className="rag-config-footer"><span>Chunking changes apply to new uploads; existing files keep their current chunks.</span><button className="feature-primary" type="submit" disabled={Boolean(busy) || !dirty}>{busy === 'save' ? 'Saving…' : <><Check size={15} /> Save RAG settings</>}</button></div></form>}
        </section>

        <div className="feature-heading rag-data-heading"><div><span className="eyebrow">{activeSpace.name}</span><h2>Knowledge library</h2><p>{documents.length} documents · {chunkCount} passages</p></div></div>
        <div className="rag-grid">
          <section className="feature-panel knowledge-panel"><div className="panel-heading"><div className="panel-icon"><BookOpen size={17} /></div><div><h3>Indexed documents</h3><p>Private to this RAG system</p></div></div><label className={`upload-dropzone ${busy === 'upload' ? 'is-busy' : ''}`}><input type="file" accept=".pdf,.txt,.md,.markdown,application/pdf,text/plain,text/markdown" onChange={uploadFile} disabled={Boolean(busy) || !embeddingReady || dirty} />{busy === 'upload' ? <LoaderCircle className="spin" size={21} /> : <Upload size={20} />}<strong>{busy === 'upload' ? 'Indexing document…' : 'Choose a document'}</strong><span>Up to 15 MB · embedded locally</span></label>
            <details className="paste-details"><summary><FilePlus2 size={15} /> Paste text instead</summary><form onSubmit={addText} className="paste-form"><input value={textTitle} onChange={(event) => setTextTitle(event.target.value)} placeholder="Document title" aria-label="Pasted document title" /><textarea value={text} onChange={(event) => setText(event.target.value)} placeholder="Paste policy, SOP, or reference text…" aria-label="Document text" rows={5} /><button type="submit" className="feature-primary" disabled={Boolean(busy) || !embeddingReady || !text.trim() || dirty}>{busy === 'text' ? 'Indexing…' : 'Add to library'}</button></form></details>
            {documents.length ? <div className="document-list">{documents.map((document) => <article className="document-row" key={document.id}><div className="document-icon"><FileText size={16} /></div><div className="document-info"><strong>{document.title}</strong><span>{document.filename} · {document.chunks} passages</span></div><button className="small-icon-button" onClick={() => deleteDocument(document.id)} disabled={Boolean(busy)} title="Remove document" aria-label={`Remove ${document.title}`}><Trash2 size={15} /></button></article>)}</div> : <p className="feature-empty">Add a reference document to this RAG system.</p>}
          </section>
          <section className="feature-panel ask-panel"><div className="panel-heading"><div className="panel-icon"><WandSparkles size={17} /></div><div><h3>Ask this RAG system</h3><p>Uses its saved retrieval and answer settings.</p></div></div><form className="rag-question-form" onSubmit={ask}><textarea value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="What does this knowledge base say about…" aria-label="Question for the knowledge base" rows={3} /><div className="rag-form-bottom"><span className="rag-model-hint">Answer model: {config.answer_model || models[0]?.name || 'Not configured'}</span><button className="feature-primary" type="submit" disabled={Boolean(busy) || !documents.length || !question.trim() || !models.length || dirty}>{busy === 'ask' ? 'Searching…' : <><Search size={15} /> Ask sources</>}</button></div></form>
            {answer && <div className="rag-answer"><div className="rag-answer-heading"><strong>{answer.model}</strong><span>{(answer.ms / 1000).toFixed(1)}s · {answer.sources.length} sources</span></div><div className="prose"><Markdown remarkPlugins={[remarkGfm]}>{answer.answer}</Markdown></div><div className="citation-list"><h4>Sources</h4>{answer.sources.map((source) => <details className="citation-card" key={source.citation}><summary><span className="citation-badge">{source.citation}</span><strong>{source.title}</strong><span>{source.page ? `p. ${source.page} · ` : ''}{Math.round(source.score * 100)}% match</span></summary><p>{source.text}</p></details>)}</div></div>}
            {!answer && !documents.length && <div className="feature-empty ask-empty"><Search size={18} /><span>Answers are retrieved only from this RAG system's documents.</span></div>}
            {queries.length > 0 && <details className="recent-queries"><summary>Recent questions <span>{queries.length}</span></summary><div>{queries.slice(0, 5).map((query, index) => <button key={query.id || `${query.question}-${index}`} onClick={() => { setQuestion(query.question); setAnswer({ answer: query.answer, model: query.model, sources: query.sources || [], ms: query.ms }); }}>{query.question}</button>)}</div></details>}
          </section>
          <section className="feature-panel drift-panel"><div className="panel-heading"><div className="panel-icon drift-icon"><ShieldAlert size={17} /></div><div><h3>Policy Drift Scanner</h3><p>Find similar clauses within this RAG system.</p></div></div><div className="drift-controls"><label>Review with<select value={judge} onChange={(event) => setJudge(event.target.value)} disabled={!models.length}>{models.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label><button className="feature-secondary" onClick={scanPolicies} disabled={Boolean(busy) || documents.length < 2 || !judge || dirty}>{busy === 'scan' ? 'Scanning…' : <><ShieldAlert size={15} /> Scan for conflicts</>}</button></div>{documents.length < 2 && <p className="drift-hint">Add at least two documents to compare clauses in this workspace.</p>}{scan && <div className="scan-results"><div className="scan-summary"><Check size={16} /> Checked {scan.checked_pairs} similar passage pairs{scan.truncated ? ' (most recent 240 passages)' : ''} · {scan.conflicts.length} potential conflicts</div>{scan.conflicts.length ? scan.conflicts.map((item, index) => <article className="conflict-card" key={`${item.a.filename}-${item.b.filename}-${index}`}><div className={`severity ${item.severity}`}>{item.severity} potential conflict</div><p>{item.reason}</p><div className="conflict-source"><strong>{item.a.title}{item.a.page ? ` · p. ${item.a.page}` : ''}</strong><span>{item.a.text}</span></div><div className="conflict-source"><strong>{item.b.title}{item.b.page ? ` · p. ${item.b.page}` : ''}</strong><span>{item.b.text}</span></div></article>) : <p className="feature-empty">No likely contradictions found. This is a review aid, not a guarantee.</p>}</div>}</section>
        </div>
      </>}</div>
    </div>
  </div>;
}