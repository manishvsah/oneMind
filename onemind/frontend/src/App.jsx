import { useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Activity,
  ArrowDownToLine,
  ArrowUpFromLine,
  BookOpen,
  Bot,
  Check,
  ChevronDown,
  CircleAlert,
  Clock3,
  FileJson,
  FileText,
  GitFork,
  MapPin,
  Menu,
  MessageSquare,
  Plus,
  Send,
  Scale,
  Settings2,
  Sparkles,
  X,
} from 'lucide-react';
import RagWorkspace from './RagWorkspace.jsx';
import EvaluationWorkspace from './EvaluationWorkspace.jsx';

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json', ...options.headers } : options.headers,
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : response.statusText || 'Request failed');
  }
  return body;
}

function downloadUrl(format, conversationId) {
  const params = new URLSearchParams({ fmt: format });
  if (conversationId) params.set('cid', conversationId);
  return `/api/export?${params}`;
}

function App() {
  const [conversations, setConversations] = useState([]);
  const [models, setModels] = useState([]);
  const [selectedModel, setSelectedModel] = useState('');
  const [conversationId, setConversationId] = useState(null);
  const [conversation, setConversation] = useState(null);
  const [activeTab, setActiveTab] = useState('chat');
  const [draft, setDraft] = useState('');
  const [city, setCity] = useState('Delhi');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [modelDialogOpen, setModelDialogOpen] = useState(false);
  const [modelForm, setModelForm] = useState({ name: '', model: '', kind: 'ollama', url: '' });
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');
  const [pendingText, setPendingText] = useState('');
  const [testResults, setTestResults] = useState(null);
  const [testing, setTesting] = useState(false);
  const messagesEndRef = useRef(null);
  const fileInputRef = useRef(null);
  const textareaRef = useRef(null);

  async function refreshConversations() {
    const rows = await api('/api/convos');
    setConversations(rows);
    return rows;
  }

  async function refreshModels() {
    const rows = await api('/api/models');
    setModels(rows);
    setSelectedModel((current) => rows.some((row) => row.name === current) ? current : rows[0]?.name || '');
    return rows;
  }

  async function refreshStatus() {
    try {
      setStatus(await api('/api/status'));
    } catch {
      setStatus(null);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([api('/api/convos'), api('/api/models'), api('/api/status')])
      .then(([conversationRows, modelRows, health]) => {
        if (!active) return;
        setConversations(conversationRows);
        setModels(modelRows);
        setSelectedModel(modelRows[0]?.name || '');
        setStatus(health);
      })
      .catch((reason) => {
        if (active) setError(`Could not connect to oneMind: ${reason.message}`);
      })
      .finally(() => active && setLoading(false));
    const timer = window.setInterval(refreshStatus, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [conversation?.messages, pendingText, busy]);

  async function openConversation(id) {
    setError('');
    try {
      const row = await api(`/api/convos/${id}`);
      setConversationId(id);
      setConversation(row);
      setActiveTab('chat');
      setTestResults(null);
      setMobileNavOpen(false);
    } catch (reason) {
      setError(reason.message);
    }
  }

  function startConversation() {
    setConversationId(null);
    setConversation(null);
    setActiveTab('chat');
    setDraft('');
    setTestResults(null);
    setError('');
    setMobileNavOpen(false);
    textareaRef.current?.focus();
  }

  async function sendMessage(text = draft) {
    const content = text.trim();
    if (!content || busy) return;
    if (!selectedModel) {
      setError('No model is available. Start Ollama or add a model to continue.');
      return;
    }
    setError('');
    setBusy(true);
    setActiveTab('chat');
    setPendingText(content);
    setDraft('');
    let id = conversationId;
    try {
      if (!id) {
        const created = await api('/api/convos', { method: 'POST' });
        id = created.id;
        setConversationId(id);
      }
      await api(`/api/convos/${id}/chat`, {
        method: 'POST',
        body: JSON.stringify({ text: content, model: selectedModel, city: city || 'Delhi' }),
      });
      const [row] = await Promise.all([api(`/api/convos/${id}`), refreshConversations()]);
      setConversation(row);
      setTestResults(null);
    } catch (reason) {
      setDraft(content);
      setError(reason.message);
      await refreshStatus();
    } finally {
      setBusy(false);
      setPendingText('');
    }
  }

  async function forkMessage(messageId) {
    try {
      const result = await api(`/api/convos/${conversationId}/fork/${messageId}`, { method: 'POST' });
      await refreshConversations();
      await openConversation(result.id);
    } catch (reason) {
      setError(reason.message);
    }
  }

  async function saveModel(event) {
    event.preventDefault();
    try {
      await api('/api/models', { method: 'POST', body: JSON.stringify(modelForm) });
      await refreshModels();
      setSelectedModel(modelForm.name.trim());
      setModelForm({ name: '', model: '', kind: 'ollama', url: '' });
      setModelDialogOpen(false);
      setError('');
    } catch (reason) {
      setError(reason.message);
    }
  }

  async function importHistory(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const result = await api('/api/import', { method: 'POST', body: await file.text() });
      setError('');
      await refreshConversations();
      window.alert(`${result.messages_added} messages imported; ${result.conversations_skipped} already existed.`);
    } catch (reason) {
      setError(`Import failed: ${reason.message}`);
    } finally {
      event.target.value = '';
    }
  }

  async function runSwitchTest() {
    if (!conversationId || busy || testing) return;
    if (!selectedModel) {
      setError('Choose a model before running a Switch Test.');
      return;
    }
    const judge = models.find((model) => model.name !== selectedModel)?.name || selectedModel;
    setTesting(true);
    setError('');
    try {
      const results = await api(`/api/convos/${conversationId}/switch-test`, {
        method: 'POST',
        body: JSON.stringify({ model: selectedModel, judge }),
      });
      setTestResults(results);
      setActiveTab('observability');
    } catch (reason) {
      setError(reason.message);
    } finally {
      setTesting(false);
    }
  }

  function handleComposerKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  }

  const connectionText = status?.ollama?.connected ? 'Ollama connected' : 'Ollama offline';

  return (
    <div className="app-shell">
      {mobileNavOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
      <aside className={`sidebar ${mobileNavOpen ? 'sidebar-open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true"><Sparkles size={19} strokeWidth={2.2} /></div>
          <div className="brand-wordmark">one<span>Mind</span><small>PERSONAL AI WORKSPACE</small></div>
          <button className="icon-button sidebar-close" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)}><X size={18} /></button>
        </div>

        <button className="new-chat-button" onClick={startConversation}>
          <Plus size={17} /> <span>New conversation</span> <kbd>⌘ K</kbd>
        </button>

        <div className="history-heading"><span>YOUR WORKSPACE</span><span>{conversations.length}</span></div>
        <div className="conversation-list">
          {conversations.map((item) => (
            <button key={item.id} className={`conversation-link ${item.id === conversationId ? 'selected' : ''}`} onClick={() => openConversation(item.id)}>
              <MessageSquare size={16} />
              <span>{item.title || 'New conversation'}</span>
            </button>
          ))}
          {!conversations.length && <p className="empty-history">Your conversations will appear here.</p>}
        </div>

        <div className="sidebar-bottom">
          <div className={`connection-card ${status?.ollama?.connected ? 'is-online' : ''}`}>
            <span className="connection-dot" />
            <div><strong>{connectionText}</strong><small>{status?.ollama?.connected ? `${status.ollama.models.length} local model${status.ollama.models.length === 1 ? '' : 's'} available` : 'Check that Ollama is running'}</small></div>
            <button className="icon-button refresh-status" aria-label="Refresh connection status" title="Refresh connection status" onClick={refreshStatus}><Activity size={16} /></button>
          </div>
          <div className="sidebar-exports">
            <span>Export workspace</span>
            <a href={downloadUrl('json')} title="Export all conversations as JSON" aria-label="Export all conversations as JSON"><FileJson size={16} /></a>
            <a href={downloadUrl('md')} title="Export all conversations as Markdown" aria-label="Export all conversations as Markdown"><FileText size={16} /></a>
          </div>
          <div className="local-note"><span className="local-lock">●</span> Your conversations stay on this device</div>
        </div>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobileNavOpen(true)}><Menu size={19} /></button>
          <div className="page-heading">
            <span className="eyebrow">ONE WORKSPACE, MANY PERSPECTIVES</span>
            <h1>{conversation?.title || (conversationId ? 'Conversation' : 'A clearer way to think')}</h1>
          </div>
          <div className="topbar-actions">
            <label className="model-picker" title="Choose which model replies">
              <Bot size={17} />
              <select aria-label="Choose a model" value={selectedModel} onChange={(event) => setSelectedModel(event.target.value)}>
                {!models.length && <option value="">No models available</option>}
                {models.map((model) => <option key={model.name} value={model.name}>{model.name}</option>)}
              </select>
              <ChevronDown size={15} />
            </label>
            <button className="icon-button add-model" title="Add a model" aria-label="Add a model" onClick={() => setModelDialogOpen(true)}><Settings2 size={18} /></button>
          </div>
        </header>

        <div className="toolbar">
          <nav className="view-tabs" aria-label="Workspace views">
            <button className={activeTab === 'chat' ? 'active' : ''} onClick={() => setActiveTab('chat')}><MessageSquare size={15} /> Chat</button>
            <button className={activeTab === 'context' ? 'active' : ''} onClick={() => setActiveTab('context')}><FileText size={15} /> Context sent</button>
            <button className={activeTab === 'observability' ? 'active' : ''} onClick={() => setActiveTab('observability')}><Activity size={15} /> Activity</button>
            <button className={activeTab === 'rag' ? 'active' : ''} onClick={() => setActiveTab('rag')}><BookOpen size={15} /> RAG</button>
            <button className={activeTab === 'evaluation' ? 'active' : ''} onClick={() => setActiveTab('evaluation')}><Scale size={15} /> Evaluate</button>
          </nav>
          <div className="toolbar-actions">
            {conversationId && <>
              <button className="quiet-action switch-test" onClick={runSwitchTest} disabled={testing || busy}><Activity size={15} /> {testing ? 'Testing…' : 'Switch Test'}</button>
              <a className="quiet-action" href={downloadUrl('md', conversationId)} title="Export this conversation"><ArrowDownToLine size={15} /><span>Export</span></a>
            </>}
            <button className="quiet-action import-action" onClick={() => fileInputRef.current?.click()}><ArrowUpFromLine size={15} /><span>Import</span></button>
            <input ref={fileInputRef} className="visually-hidden" type="file" accept=".json,application/json" onChange={importHistory} />
          </div>
        </div>

        {error && <div className="error-banner" role="alert"><CircleAlert size={17} /><span>{error}</span><button aria-label="Dismiss" onClick={() => setError('')}><X size={16} /></button></div>}

        <section className={`content-area ${activeTab === 'chat' ? 'chat-area' : ''}`}>
          {loading ? <div className="loading-state"><span className="spinner" /> Loading workspace…</div> : (
            <>
              {activeTab === 'chat' && <>
                {!conversation && !pendingText && <Welcome onPrompt={sendMessage} modelCount={models.length} />}
                <div className="message-stack">
                  {conversation?.messages?.map((message) => (
                    <article key={message.id} className={`message-row ${message.role}`}>
                      <div className={`avatar ${message.role}`} aria-hidden="true">{message.role === 'user' ? 'Y' : <Sparkles size={16} />}</div>
                      <div className="message-content">
                        <div className="message-meta"><strong>{message.role === 'user' ? 'You' : message.model}</strong><span>{message.role === 'assistant' ? 'oneMind response' : 'Your message'}</span></div>
                        <div className="prose"><Markdown remarkPlugins={[remarkGfm]}>{message.content}</Markdown></div>
                        {message.role === 'assistant' && <button className="fork-button" onClick={() => forkMessage(message.id)}><GitFork size={14} /> Fork from here</button>}
                      </div>
                    </article>
                  ))}
                  {pendingText && <>
                    <article className="message-row user"><div className="avatar user">Y</div><div className="message-content"><div className="message-meta"><strong>You</strong><span>Your message</span></div><div className="prose"><p>{pendingText}</p></div></div></article>
                    <article className="message-row assistant"><div className="avatar assistant"><Sparkles size={16} /></div><div className="message-content"><div className="message-meta"><strong>{selectedModel || 'oneMind'}</strong><span>Thinking</span></div><div className="thinking"><span /><span /><span /></div></div></article>
                  </>}
                  <div ref={messagesEndRef} />
                </div>
              </>}
              {activeTab === 'context' && <ContextView conversation={conversation} />}
              {activeTab === 'observability' && <ActivityView conversation={conversation} testResults={testResults} />}
              {activeTab === 'rag' && <RagWorkspace models={models} status={status} />}
              {activeTab === 'evaluation' && <EvaluationWorkspace models={models} />}
            </>
          )}
        </section>

        {activeTab === 'chat' && <div className="composer-wrap">
          <form className="composer" onSubmit={(event) => { event.preventDefault(); sendMessage(); }}>
            <textarea ref={textareaRef} rows="1" value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={handleComposerKeyDown} placeholder={selectedModel ? 'Message oneMind…' : 'Add or connect a model to start'} aria-label="Message oneMind" disabled={busy} />
            <div className="composer-bottom">
              <label className="city-input"><MapPin size={14} /><input value={city} onChange={(event) => setCity(event.target.value)} aria-label="City for weather context" placeholder="City" /></label>
              <span className="composer-hint"><kbd>↵</kbd> to send <span>·</span> <kbd>⇧ ↵</kbd> for a new line</span>
              <button className="send-button" type="submit" disabled={!draft.trim() || busy || !selectedModel} aria-label="Send message">{busy ? <span className="button-spinner" /> : <Send size={17} />}<span>Send</span></button>
            </div>
          </form>
          <p className="privacy-caption"><Clock3 size={12} /> Private by design. Model providers receive only the context needed to reply.</p>
        </div>}
      </main>

      {modelDialogOpen && <div className="dialog-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModelDialogOpen(false)}>
        <section className="model-dialog" role="dialog" aria-modal="true" aria-labelledby="model-dialog-title">
          <div className="dialog-heading"><div className="dialog-icon"><Bot size={19} /></div><button className="icon-button" aria-label="Close" onClick={() => setModelDialogOpen(false)}><X size={18} /></button></div>
          <h2 id="model-dialog-title">Connect a model</h2>
          <p className="dialog-copy">Connect Ollama, ChatGPT, Claude, or another OpenAI-compatible endpoint.</p>
          <form onSubmit={saveModel} className="model-form">
            <label>Display name<input required value={modelForm.name} onChange={(event) => setModelForm({ ...modelForm, name: event.target.value })} placeholder="My local model" /></label>
            <label>Provider<select value={modelForm.kind} onChange={(event) => setModelForm({ ...modelForm, kind: event.target.value })}><option value="ollama">Ollama</option><option value="chatgpt">ChatGPT</option><option value="claude">Claude</option><option value="openai">OpenAI-compatible</option></select></label>
            <label>Model ID<input required value={modelForm.model} onChange={(event) => setModelForm({ ...modelForm, model: event.target.value })} placeholder={modelForm.kind === 'chatgpt' ? 'gpt-4o-mini' : modelForm.kind === 'claude' ? 'claude-3-5-haiku-latest' : 'llama3.2'} /></label>
            {modelForm.kind === 'openai' && <label>Server URL<input required value={modelForm.url} onChange={(event) => setModelForm({ ...modelForm, url: event.target.value })} placeholder="http://localhost:1234" /></label>}
            {modelForm.kind === 'chatgpt' && <p className="credential-note">Set <code>OPENAI_API_KEY</code> in the server environment before using ChatGPT.</p>}
            {modelForm.kind === 'claude' && <p className="credential-note">Set <code>ANTHROPIC_API_KEY</code> in the server environment before using Claude.</p>}
            <div className="dialog-actions"><button type="button" className="secondary-button" onClick={() => setModelDialogOpen(false)}>Cancel</button><button type="submit" className="primary-button"><Check size={16} /> Save model</button></div>
          </form>
        </section>
      </div>}
    </div>
  );
}

function Welcome({ onPrompt, modelCount }) {
  const prompts = [
    { title: 'Untangle an idea', text: 'Help me think through an idea I have…', icon: Sparkles },
    { title: 'Write something', text: 'Help me draft a clear, thoughtful email…', icon: FileText },
    { title: 'Learn a topic', text: 'Explain a difficult topic in simple terms…', icon: Bot },
  ];
  return <div className="welcome">
    <div className="welcome-mark"><Sparkles size={22} /></div>
    <p className="eyebrow">A THOUGHTFUL SPACE FOR BIG QUESTIONS</p>
    <h2>Good thinking starts<br />with one conversation.</h2>
    <p className="welcome-copy">Bring a question, explore it with your models, and keep the whole thread in one place.</p>
    {!modelCount && <div className="no-model-note"><CircleAlert size={16} /> Connect Ollama or add a model to begin.</div>}
    <div className="prompt-grid">{prompts.map(({ title, text, icon: Icon }) => <button key={title} className="prompt-card" onClick={() => onPrompt(text)} disabled={!modelCount}><Icon size={17} /><span><strong>{title}</strong><small>{text}</small></span><Plus size={15} className="prompt-plus" /></button>)}</div>
  </div>;
}

function ContextView({ conversation }) {
  if (!conversation) return <EmptyPanel title="Context sent" text="Start a conversation to see exactly what each model receives." icon={FileText} />;
  return <div className="detail-view">
    <div className="section-title"><div><span className="eyebrow">TRANSPARENCY</span><h2>Context sent</h2></div><span className="section-count">{conversation.runs.length} model calls</span></div>
    <div className="summary-panel"><span className="summary-label">ROLLING SUMMARY</span><p>{conversation.summary || 'No summary yet. Your recent conversation history is sent directly.'}</p></div>
    <div className="run-list">{conversation.runs.map((run, index) => <details className="run-item" key={run.id || `${run.model}-${index}`} open={index === 0}>
      <summary><span className="run-icon"><Bot size={16} /></span><span className="run-title"><strong>{run.model}</strong><small>{run.reason}</small></span><span className="run-time">{(run.ms / 1000).toFixed(1)}s</span><ChevronDown size={16} className="run-chevron" /></summary>
      <div className="payload-list">{run.payload.map((item, payloadIndex) => <div className="payload-item" key={`${item.role}-${payloadIndex}`}><span>{item.role}</span><pre>{item.content}</pre></div>)}</div>
    </details>)}</div>
    {!conversation.runs.length && <p className="muted-empty">No model calls yet.</p>}
  </div>;
}

function ActivityView({ conversation, testResults }) {
  if (!conversation) return <EmptyPanel title="Conversation activity" text="Model response times, token counts, and switch tests will show up here." icon={Activity} />;
  const runs = conversation.runs;
  const total = (key) => runs.reduce((value, run) => value + (run[key] || 0), 0);
  const average = runs.length ? (total('ms') / runs.length / 1000).toFixed(1) : '0.0';
  return <div className="detail-view">
    <div className="section-title"><div><span className="eyebrow">MEASURE WHAT MATTERS</span><h2>Conversation activity</h2></div></div>
    <div className="metric-grid"><Metric label="Model calls" value={runs.length} /><Metric label="Avg. response" value={`${average}s`} /><Metric label="Tokens in" value={total('in_tok').toLocaleString()} /><Metric label="Tokens out" value={total('out_tok').toLocaleString()} /></div>
    {testResults && <div className="test-results"><h3>Switch Test results</h3>{testResults.map((item, index) => <article key={`${item.question}-${index}`}><span>QUESTION {index + 1}</span><p>{item.question}</p><div className="test-answer"><small>NEW MODEL</small><p>{item.new}</p></div><div className="test-verdict"><Check size={15} /><span>{item.verdict}</span></div></article>)}</div>}
    <div className="activity-list"><h3>Recent model calls</h3>{runs.length ? runs.map((run, index) => <div className="activity-row" key={run.id || index}><div className={`activity-status ${run.error ? 'failed' : ''}`}><span /></div><div className="activity-info"><strong>{run.model}</strong><small>{new Date(run.created * 1000).toLocaleString()} · {run.reason}</small>{run.error && <p className="activity-error">{run.error}</p>}</div><span className="activity-duration">{(run.ms / 1000).toFixed(1)}s</span></div>) : <p className="muted-empty">No model calls recorded yet.</p>}</div>
  </div>;
}

function Metric({ label, value }) {
  return <div className="metric"><span>{label}</span><strong>{value}</strong></div>;
}

function EmptyPanel({ title, text, icon: Icon }) {
  return <div className="empty-panel"><div className="empty-panel-icon"><Icon size={20} /></div><h2>{title}</h2><p>{text}</p></div>;
}

export default App;