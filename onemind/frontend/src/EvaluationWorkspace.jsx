import { useEffect, useState } from 'react';
import { AlertTriangle, ArrowUpRight, Check, LoaderCircle, Scale, Sparkles } from 'lucide-react';

async function request(url, options = {}) {
  const response = await fetch(url, { ...options, headers: options.body ? { 'Content-Type': 'application/json' } : undefined });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || response.statusText || 'Request failed');
  return body;
}

const dimensions = [
  ['correctness', 'Correctness'],
  ['relevance', 'Relevance'],
  ['completeness', 'Completeness'],
  ['instruction_following', 'Instruction following'],
];
const PEER_JUDGE = '__peers__';

export default function EvaluationWorkspace({ models }) {
  const [evaluationType, setEvaluationType] = useState('chat');
  const [prompt, setPrompt] = useState('');
  const [reference, setReference] = useState('');
  const [judge, setJudge] = useState(PEER_JUDGE);
  const [selected, setSelected] = useState([]);
  const [ragSpaces, setRagSpaces] = useState([]);
  const [ragSpaceId, setRagSpaceId] = useState('');
  const [history, setHistory] = useState([]);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setJudge((current) => current === PEER_JUDGE && models.length > 1 ? current : models.some((item) => item.name === current) ? current : models.length > 1 ? PEER_JUDGE : models[0]?.name || '');
    setSelected((current) => current.length ? current.filter((name) => models.some((item) => item.name === name)) : models.map((item) => item.name));
  }, [models]);

  useEffect(() => {
    Promise.all([request('/api/evaluations'), request('/api/rag/spaces')])
      .then(([runs, spaces]) => {
        setHistory(runs); setRagSpaces(spaces);
        setRagSpaceId((current) => spaces.some((space) => String(space.id) === String(current))
          ? current : spaces.length ? String(spaces[0].id) : '');
      })
      .catch((reason) => setError(reason.message));
  }, []);

  useEffect(() => {
    setSelected((current) => judge === PEER_JUDGE
      ? models.map((item) => item.name)
      : current.filter((name) => name !== judge && models.some((item) => item.name === name)));
  }, [judge, models]);

  function toggleModel(name) {
    setSelected((current) => current.includes(name) ? current.filter((item) => item !== name) : [...current, name]);
  }

  async function runEvaluation(event) {
    event.preventDefault();
    setBusy(true); setError(''); setResult(null);
    try {
      const value = await request('/api/evaluations', {
        method: 'POST',
        body: JSON.stringify({ prompt, reference, models: selected, judge,
          evaluation_type: evaluationType, rag_space_id: evaluationType === 'rag' ? Number(ragSpaceId) : null }),
      });
      setResult(value);
      setHistory((current) => [value, ...current]);
    } catch (reason) { setError(reason.message); }
    finally { setBusy(false); }
  }

  return <div className="feature-workspace evaluation-workspace">
    <div className="feature-heading">
      <div><span className="eyebrow">CONTROLLED, REPEATABLE COMPARISONS</span><h2>Model evaluation</h2><p>Give every model the same task, then compare answers with an independent judge or rotating peer judges.</p></div>
      <div className="eval-stamp"><Scale size={19} /><span>LLM AS JUDGE</span></div>
    </div>
    <div className="eval-mode-toggle" role="group" aria-label="Evaluation type"><button type="button" className={evaluationType === 'chat' ? 'active' : ''} onClick={() => setEvaluationType('chat')}>Model responses</button><button type="button" className={evaluationType === 'rag' ? 'active' : ''} onClick={() => setEvaluationType('rag')}>RAG system</button></div>
    {error && <div className="feature-error" role="alert"><AlertTriangle size={16} /><span>{error}</span></div>}
    <form className="eval-form feature-panel" onSubmit={runEvaluation}>
      {evaluationType === 'rag' && <label className="judge-picker rag-eval-picker">RAG system<select value={ragSpaceId} onChange={(event) => setRagSpaceId(event.target.value)} required><option value="">Select a saved RAG system</option>{ragSpaces.map((space) => <option key={space.id} value={space.id}>{space.name}</option>)}</select><small>Candidate models answer with this system's saved documents and retrieval settings.</small></label>}
      <label className="eval-label">{evaluationType === 'rag' ? 'Evaluation question' : 'Evaluation prompt'}<textarea required rows={3} value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder={evaluationType === 'rag' ? 'Ask a question answerable from the selected RAG system…' : 'Ask a task you want to compare across models…'} /></label>
      <label className="eval-label">Ideal or reference answer<textarea required rows={3} value={reference} onChange={(event) => setReference(event.target.value)} placeholder="Write what a high-quality answer should include. The judge scores against this reference." /></label>
      <div className="eval-settings">
        <fieldset className="candidate-picker"><legend>Candidate models</legend><div className="candidate-list">{models.filter((item) => judge === PEER_JUDGE || item.name !== judge).map((item) => <label key={item.name} className="candidate-option"><input type="checkbox" checked={selected.includes(item.name)} onChange={() => toggleModel(item.name)} /><span className="checkbox-custom"><Check size={12} /></span><span>{item.name}</span><small>{item.kind}</small></label>)}</div>{models.length < 2 && <p>Add at least two models so each answer can get an independent judge.</p>}{models.length > 1 && <p>{judge === PEER_JUDGE ? 'Each model scores every other model; no model judges itself.' : 'The judge is excluded from candidates to avoid self-scoring.'}</p>}</fieldset>
        <label className="judge-picker">Judge strategy<select value={judge} onChange={(event) => setJudge(event.target.value)} required><option value={PEER_JUDGE} disabled={models.length < 2}>Rotate peer judges</option>{models.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select><small>{judge === PEER_JUDGE ? 'All selected models are evaluated and scored by their peers.' : 'One independent model reviews every candidate response.'}</small></label>
      </div>
      <div className="eval-submit-row"><span>Scores: 1 (weak) to 5 (excellent) across {evaluationType === 'rag' ? 'five dimensions, including groundedness' : 'four dimensions'}.</span><button className="feature-primary" type="submit" disabled={busy || !prompt.trim() || !reference.trim() || !selected.length || !judge || (evaluationType === 'rag' && !ragSpaceId)}>{busy ? <><LoaderCircle className="spin" size={15} /> Evaluating…</> : <><Sparkles size={15} /> {evaluationType === 'rag' ? 'Evaluate RAG' : 'Run evaluation'}</>}</button></div>
    </form>
    {busy && <div className="eval-progress"><LoaderCircle className="spin" size={18} /><span>{evaluationType === 'rag' ? 'Retrieving evidence, generating answers, and scoring source grounding…' : 'Models are answering in sequence, then the judge scores each response.'}</span></div>}
    {result && <EvaluationResult run={result} />}
    {history.length > 0 && <section className="eval-history"><div className="feature-subheading"><div><span className="eyebrow">SAVED IN SQLITE</span><h3>Recent evaluations</h3></div><span>{history.length}</span></div>{history.slice(0, 8).map((run) => <details className="eval-history-item" key={run.id}><summary><span>{run.prompt}</span><small>{run.evaluation_type === 'rag' ? `RAG · ${run.rag_space_name || 'workspace'}` : 'Chat'} · Judge: {run.judge_model}</small><ArrowUpRight size={15} /></summary><div className="history-results">{run.results?.map((row, index) => <div key={`${row.model}-${index}`}><strong>{row.model}</strong><span>{row.score == null ? row.error || 'No score' : `${Number(row.score).toFixed(2)} / 5`}</span></div>)}</div></details>)}</section>}
  </div>;
}

function EvaluationResult({ run }) {
  const scored = run.results.filter((item) => item.score != null);
  const scoreDimensions = run.evaluation_type === 'rag' ? [...dimensions, ['groundedness', 'Groundedness']] : dimensions;
  return <section className="evaluation-results"><div className="feature-subheading"><div><span className="eyebrow">RUN #{run.id} · {run.evaluation_type === 'rag' ? `RAG: ${run.rag_space_name}` : 'CHAT'} · JUDGED BY {run.judge_model}</span><h3>Comparison results</h3></div><span>{scored.length} scored</span></div><div className="result-grid">{run.results.map((item) => <article className="result-card" key={item.model}><div className="result-card-heading"><div><span className="eyebrow">MODEL</span><h4>{item.model}</h4></div><div className={`overall-score ${item.score == null ? 'no-score' : ''}`}>{item.score == null ? '—' : Number(item.score).toFixed(2)}<small>/ 5</small></div></div>{item.error ? <p className="result-error"><AlertTriangle size={14} />{item.error}</p> : <><div className="score-list">{scoreDimensions.map(([key, label]) => <div className="score-row" key={key}><span>{label}</span><strong>{Number(item[key]).toFixed(1)}</strong><div className="score-track"><i style={{ width: `${Number(item[key]) * 20}%` }} /></div></div>)}</div><p className="judge-reasoning">{item.reasoning}</p>{run.evaluation_type === 'rag' && item.sources?.length > 0 && <details className="candidate-answer"><summary>View retrieved evidence ({item.sources.length})</summary>{item.sources.map((source) => <p key={source.citation}><strong>{source.citation} · {source.title}</strong><br />{source.text}</p>)}</details>}<details className="candidate-answer"><summary>Read model response</summary><p>{item.answer}</p></details></>}</article>)}</div></section>;
}