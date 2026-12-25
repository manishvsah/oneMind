# oneMind
## Engineering, Workflow, and Interview Guide

**A local-first workspace for multi-model chat, grounded document answers, policy review, and model evaluation**
**Guide prepared:** 23 December 2026

This guide describes the implemented project, how its components connect, how to run and demonstrate it, and how to discuss its design in an AI engineering interview. It is intentionally honest about what the current prototype does and what would be required before production use.

---

## 1. Project at a Glance

oneMind is a browser-based AI workspace backed by a Python API and a local SQLite database. A user can move between several language models without losing a conversation, ask questions over local reference documents, inspect the evidence sent to a model, compare answers with an LLM judge, and flag policy passages that may contradict one another.

The project brings together four related workflows:

- **Multi-model conversation:** Continue one conversation with Ollama, ChatGPT, Claude, or a registered OpenAI-compatible endpoint.
- **Grounded document Q&A:** Index PDF, text, or Markdown documents locally and answer questions with citations to retrieved passages.
- **Policy Drift Scanner:** Find semantically similar clauses across documents, then ask a selected model whether the passages conflict.
- **LLM-as-judge evaluation:** Give models the same task and reference answer, then score their responses using either one independent judge or rotating peer judges.

The interface also supports conversation import, export, forking, switch tests, context inspection, response metrics, and optional live-weather enrichment.

### Problem it addresses

AI experiments commonly end up split across provider dashboards, local model runners, document folders, and spreadsheets. That makes it hard to compare models fairly, keep conversational context when switching models, identify what evidence informed an answer, or audit why a response was produced.

oneMind creates one inspectable workflow for those tasks. Its document features are especially useful for policy and support scenarios: a person can ask what a policy says, inspect the cited passages, and review potentially conflicting clauses before relying on an answer.

### Design goals

1. Keep the product useful as a real local tool, not just a model demo.
2. Make model, context, evidence, and evaluation choices visible.
3. Keep document embeddings local by default.
4. Store conversations and evaluation history in a simple local database.
5. Keep provider implementations replaceable behind a common gateway.
6. Treat model judgments as decision support, not ground truth.

---

## 2. User Workflows

### 2.1 Start and continue a conversation

1. The frontend loads the model list and conversation history from FastAPI.
2. The user selects a model and sends a prompt.
3. The backend loads the conversation and builds a context payload: system instructions, any rolling summary, recent messages, optional enrichment, and the new question.
4. The provider gateway routes the request to the selected provider.
5. The assistant answer and a run record are written to SQLite. The run record includes the model, context payload, latency, token counts, and any error.
6. The UI renders the response as Markdown and lets the user inspect the exact context sent.

When a user switches models mid-conversation, the context builder adds a handoff note. Conversations retain the model associated with each message so a user can see which model said what.

### 2.2 Ask questions over documents

1. In the **RAG** tab, select a saved RAG system or create a new one. Each named system isolates its own documents, query history, and retrieval/answer settings. Upload a PDF, TXT, or Markdown file, or paste text.
2. For PDFs, `pypdf` extracts text page by page. Text documents are treated as a single page.
3. Text is normalized and split using that RAG system's saved chunk size and overlap (defaults: 1,200 characters and 180 characters). PDF page numbers travel with their chunks.
4. The local Ollama embedding endpoint converts each chunk to a vector using the saved embedding model (`nomic-embed-text` by default). Embedding requests are batched in groups of up to 32 passages.
5. The chunk text, page, document metadata, and vector serialized as JSON are stored in SQLite.
6. On a question, the backend embeds the question, computes cosine similarity only against that RAG system's vectors, applies its minimum-similarity threshold, and returns up to its configured top-k passages (default five).
7. Those passages are labeled `[S1]` through `[Sk]` and passed to the configured or selected answer model with the saved system instructions.
8. The UI displays the answer and expandable source excerpts with document names, PDF pages when available, and a similarity indicator. The question, answer, and sources are saved in RAG history.

The similarity display is a ranking signal, not a calibrated probability that a passage is correct. Chunking settings apply to new ingestions; existing files are not automatically re-chunked. The embedding model cannot be changed while documents remain indexed, avoiding comparisons between vectors from different embedding spaces. A RAG system can be evaluated from the Evaluate tab against a reference answer, with an additional groundedness score and the retrieved evidence saved for review.

### 2.3 Review policy drift

Policies often evolve at different times across teams or files. The **Policy Drift Scanner** compares passages from different documents, ranks semantically similar pairs, and submits the most relevant pairs to a selected judge model.

The current scan considers up to the most recent 240 passages, keeps cross-document pairs with cosine similarity of at least 0.55, and asks the judge to return a structured conflict flag, severity, and short reason for up to eight pairs. The UI presents both passages side by side so a human can review them.

This is a review queue, not a compliance determination. Similar text can be non-conflicting, a judge can miss an actual conflict, and only the candidate pairs that pass the similarity threshold are reviewed.

### 2.4 Evaluate models fairly

The **Evaluate** tab accepts a prompt, an ideal/reference answer, selected candidate models, and a judging strategy. In chat mode, each candidate receives the same prompt. In RAG mode, each candidate answers using the selected saved RAG system and the judge also sees the retrieved passages. The judge scores correctness, relevance, completeness, and instruction-following from 1 to 5; RAG mode adds a groundedness score for evidence support and citation use. The overall score is the mean of the applicable dimensions.

Two judging strategies are available:

- **Single independent judge:** One selected model scores all candidates. The selected judge is excluded from the candidate list to avoid self-scoring.
- **Peer cross-judging:** Every selected model answers. Each answer is scored by every other selected model, never by its author. Per-dimension scores are averaged across the reviewers.

Runs, per-model results, RAG workspace association, retrieved sources, and scores are saved in SQLite. A failed model or malformed judge response is recorded as an error instead of silently appearing as a valid score. LLM-as-judge scores are useful for structured comparison, but they are subjective and should be calibrated against human ratings and task-specific tests before being used as a quality gate.

### 2.5 Conversation tools

- **Context sent:** Shows rolling summary and the payload sent for prior model calls.
- **Activity:** Shows call counts, errors, model switches, latency, and token metrics.
- **Switch Test:** Replays up to five past questions against another model and asks a judge to compare each new answer with the original.
- **Fork:** Creates a new conversation containing messages up to the selected assistant response.
- **Import:** Parses ChatGPT and Claude export JSON formats, deduplicating conversations and messages.
- **Export:** Downloads an individual conversation or all conversations as JSON or Markdown.
- **Weather enrichment:** If a prompt contains weather-related terms, the backend looks up the requested city with Open-Meteo and adds current/forecast information to the model context.

---

## 3. System Architecture

```text
┌──────────────────────────────────────────────────────────┐
│ React + Vite browser UI                                  │
│ Chat | Context | Activity | RAG | Evaluate                │
└───────────────────────────┬──────────────────────────────┘
                            │ HTTP / JSON / multipart upload
                            ▼
┌──────────────────────────────────────────────────────────┐
│ FastAPI application                                      │
│ Routes | Chat service | RAG service | Evaluation service │
└──────────────┬─────────────────────┬─────────────────────┘
               │                     │
               ▼                     ▼
┌────────────────────────┐  ┌──────────────────────────────┐
│ SQLite                 │  │ Provider gateway             │
│ chats, runs, vectors,  │  │ Ollama | ChatGPT | Claude    │
│ RAG queries, eval runs │  │ OpenAI-compatible endpoints  │
└────────────────────────┘  └──────────────┬───────────────┘
                                          │
                            ┌─────────────┴───────────────┐
                            ▼                             ▼
                   Local Ollama API               Hosted provider APIs
                   chat + embeddings              only when selected
```

### Request flow: ordinary chat

```text
Browser → FastAPI route → load conversation/history
        → context builder → provider gateway → selected model
        → persist messages and run metrics → browser renders answer
```

### Request flow: RAG

```text
Upload/paste → extract text → chunk with page metadata
             → local Ollama embeddings → SQLite chunks/vectors
Question → embed question → cosine-rank chunks → top five evidence passages
         → selected chat model → answer with source labels → save query history
```

### Request flow: evaluation

```text
Prompt + reference + candidates + judging strategy
      → ask each candidate the same prompt
      → judge each answer (single judge or other peers)
      → validate scores → calculate averages → persist run and results
```

### Important architectural boundary

Routes in `main.py` wire HTTP requests to services and repositories. Business decisions live in `services.py`, `context.py`, `rag.py`, and `evaluation.py`. Provider-specific HTTP behavior lives in `providers.py`. SQLite operations live in `db.py`. This makes it possible to test services with fake providers without calling the network and to replace one provider without changing chat or RAG logic.

---

## 4. Technology Stack

| Area | Technology | Role in oneMind |
| --- | --- | --- |
| Frontend | React 18 | Interactive, component-based chat and workflow tabs |
| Frontend build | Vite 6 | Development server, API proxy, optimized production assets |
| UI components | lucide-react | Consistent action and status icons |
| Answer rendering | react-markdown, remark-gfm | Markdown and GitHub-flavored Markdown responses |
| Backend | Python 3, FastAPI | Typed HTTP endpoints, validation, async file upload |
| Validation | Pydantic | Request schemas for chat, documents, and evaluations |
| Persistence | SQLite | Local relational storage for models, chats, documents, vectors, and evaluations |
| Local models | Ollama | Local chat completions and embeddings |
| Embeddings | nomic-embed-text | Local text-vector generation by default |
| PDF extraction | pypdf | Page-aware text extraction from PDF files |
| HTTP | httpx | Provider, Ollama, and weather API requests |
| External weather | Open-Meteo | Optional geocoding and forecast enrichment |

### Why this stack?

- **React + Vite** provides a fast frontend development loop and a static production bundle.
- **FastAPI** offers clear request models and straightforward composition with Python AI libraries and services.
- **SQLite** is easy to run locally without a separate database server and is appropriate for a single-user prototype.
- **Ollama** supports local inference and local embeddings, making a useful offline-capable workflow possible.
- **Provider adapters** keep vendor request formats out of the application services.

---

## 5. Providers and Model Onboarding

Each registered model has a display name, model identifier, provider kind, and optional endpoint URL. The database does not store API keys.

### Supported provider paths

- **Ollama:** Uses the configured local Ollama base URL, defaulting to `http://localhost:11434`.
- **ChatGPT:** Calls OpenAI's chat-completions API using `OPENAI_API_KEY` from the server environment.
- **Claude:** Calls Anthropic's Messages API using `ANTHROPIC_API_KEY`. System messages are sent in Anthropic's separate `system` field.
- **OpenAI-compatible:** Calls a user-configured `/v1/chat/completions` endpoint and optionally uses `OPENAI_COMPAT_API_KEY`.

The same provider gateway accepts a normalized model row and message list. Each adapter converts that common representation into the provider's HTTP format and converts the response back into a shared `Reply` object with text and token counts.

### Credential and privacy boundary

Credentials are read from server environment variables and are not written to SQLite. However, selecting a hosted provider means prompts and any included context are sent to that provider. In RAG mode, the selected answer model receives the question and retrieved document excerpts. The embedding operation itself uses the local Ollama endpoint by default.

Never commit provider keys to source control. The local database contains prompts, responses, source text, and vectors; the current app does not encrypt that database or provide user authentication.

---

## 6. Conversation Context and Memory

The context builder constructs every ordinary chat request. It starts with a system note, adds a rolling summary if one exists, includes recent history, adds enrichment when applicable, and appends the current user question.

The current history policy is:

- Up to eight unsummarized messages are kept as the recent tail.
- When a model switch occurs after the history exceeds that tail, older messages are eligible for summarization.
- The summary prompt asks the chosen model to preserve facts, numbers, places, decisions, and open questions, in fewer than 150 words.
- If summarization fails, the current tail is still sent so a temporary summarizer issue does not block the chat.
- A model-switch note identifies the previous assistant model to help the newly selected model continue the thread.

The context-inspection tab exposes the actual stored payload for each model call. This supports debugging prompt behavior and makes model handoffs more explainable.

---

## 7. Retrieval and Vector Storage Details

### Current implementation

- PDF pages are extracted separately so the source page can be shown to the user.
- Chunking is character-based, up to 1,200 characters, with 180 characters of overlap.
- Embeddings are requested from Ollama's `/api/embed` endpoint in batches of at most 32 texts.
- Each embedding is serialized as JSON text in the `rag_chunks` SQLite table.
- Query vectors and chunk vectors are compared with cosine similarity in Python.
- The five highest-scoring chunks are included in the answer prompt.

### Why SQLite instead of a dedicated vector database?

This project favors a small local setup and a transparent implementation. At the current scale, a straightforward scan is easy to inspect and test. It is not an approximate-nearest-neighbor index: query cost grows linearly with the number of indexed chunks, and vectors are stored as JSON rather than a compact binary or native vector type.

A sensible scale-up path is to introduce an embedding repository interface and move the same chunk metadata into SQLite FTS5, FAISS, Qdrant, or PostgreSQL with pgvector. The API and RAG service should continue to depend on retrieval behavior rather than vendor-specific SQL.

### Current limitations

- Image-only/scanned PDFs have no OCR path and may produce no readable chunks.
- Retrieval selects the top five results even when every similarity score is weak.
- Similarity values shown in the UI are not calibrated confidence values.
- There is no reranker, query rewriting, hybrid keyword/vector search, or benchmark dataset yet.
- Chunk size and overlap are fixed constants rather than per-document settings.

These are good interview topics because they lead naturally to measurable improvements rather than speculative features.

---

## 8. Data Model

All application data is stored in `onemind/onemind.db`.

| Table | Contents |
| --- | --- |
| `models` | Display name, provider model ID, provider kind, optional endpoint URL |
| `convos` | Conversation title, creation time, rolling summary, summary checkpoint |
| `messages` | User/assistant content, model name, parent conversation, creation time |
| `runs` | Model used, reason/context payload, latency, token counts, provider error, timestamp |
| `imports` | Import source ID mapped to an existing conversation for deduplication |
| `rag_spaces` | Named RAG system and saved chunking, retrieval, embedding, answer-model, and prompt configuration |
| `rag_documents` | Owning RAG system, document title, filename, creation time |
| `rag_chunks` | Document ID, ordinal, page, chunk text, serialized embedding vector |
| `rag_queries` | RAG system, question, selected model, answer, cited sources, latency, timestamp |
| `eval_runs` | Evaluation type (chat/RAG), RAG system when applicable, prompt, reference answer, judge strategy, timestamp |
| `eval_results` | Candidate answer, dimension scores including groundedness, retrieved sources, overall score, judge reasoning, error |

The database initializer creates missing tables and adds the instruction-following score column when opening a database from the previous schema. This is a lightweight startup migration, not a general migration framework.

---

## 9. HTTP API Overview

FastAPI serves the production React shell at `/` and hashed Vite assets under `/assets/`.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/status` | API, SQLite, Ollama, embedding-model, and credential readiness |
| `GET`, `POST` | `/api/models` | List or register model providers |
| `GET`, `POST` | `/api/convos` | List or create conversations |
| `GET` | `/api/convos/{id}` | Conversation messages and run payloads |
| `POST` | `/api/convos/{id}/chat` | Send a message through a selected model |
| `POST` | `/api/convos/{id}/fork/{message_id}` | Fork the conversation at an answer |
| `POST` | `/api/convos/{id}/switch-test` | Compare another model on past questions |
| `GET` | `/api/rag/documents` | List indexed documents and chunk counts |
| `GET`, `POST` | `/api/rag/spaces` | List saved RAG systems or create one |
| `PUT` | `/api/rag/spaces/{id}` | Edit RAG configuration |
| `POST` | `/api/rag/documents/upload` | Upload PDF, TXT, or Markdown into a selected system (maximum 15 MB) |
| `POST` | `/api/rag/documents/text` | Index pasted text into a selected system |
| `DELETE` | `/api/rag/documents/{id}?space_id={id}` | Delete a selected system's document and chunks |
| `GET` | `/api/rag/queries` | List recent RAG questions and citations |
| `POST` | `/api/rag/ask` | Retrieve evidence from a selected system and generate a cited answer |
| `POST` | `/api/rag/scan?judge={name}&space_id={id}` | Scan similar clauses within one system for conflicts |
| `POST`, `GET` | `/api/evaluations` | Run an evaluation or read saved evaluation history |
| `POST` | `/api/import` | Import ChatGPT/Claude conversation export data |
| `GET` | `/api/export` | Export conversation(s) as JSON or Markdown |

Pydantic validates request bodies. Known missing resources return 404, invalid requests return 400, unsupported upload formats return 415, and provider/runtime errors return 502 responses.

---

## 10. Repository Map

| File or directory | Responsibility |
| --- | --- |
| `app/main.py` | FastAPI app, dependency wiring, provider registry, HTTP routes |
| `app/db.py` | SQLite schema, repositories, small startup migration |
| `app/providers.py` | Ollama, ChatGPT, Claude, and OpenAI-compatible adapters |
| `app/context.py` | Context assembly, summaries, optional weather enrichment |
| `app/services.py` | Chat service, fork, switch test, export use cases |
| `app/rag.py` | Text chunking, local embeddings, cosine retrieval, policy drift scan |
| `app/evaluation.py` | Candidate calls, judge prompt, score parsing, peer scoring |
| `app/importers.py` | ChatGPT/Claude export parsers and deduplication |
| `frontend/src/App.jsx` | Main shell, navigation, conversation views, provider onboarding |
| `frontend/src/RagWorkspace.jsx` | Document library, cited answers, Policy Drift Scanner |
| `frontend/src/EvaluationWorkspace.jsx` | Candidate/judge selection, scores, evaluation history |
| `frontend/src/styles.css` | Responsive visual system, layout, mobile rules |
| `vite.config.js` | Vite dev proxy and production output path |
| `static/` | Built React assets served by FastAPI |

The source of the frontend is in `frontend/`; files in `static/` are generated by the production build and should not be edited manually.

---

## 11. Setup and Runbook

### Prerequisites

- Python 3 and Node.js/npm.
- Ollama installed and running for local models and document embeddings.
- At least one Ollama chat model.
- `nomic-embed-text` for the default local RAG embedding path.
- API keys only if using hosted ChatGPT or Claude providers.

### First-time setup (macOS/Linux, from the workspace root)

```sh
python3 -m venv .venv
source .venv/bin/activate
cd onemind
python -m pip install -r requirements.txt
npm install
ollama pull nomic-embed-text
npm run build
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`. To use a hosted provider, set `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in the shell before starting the server. For OpenAI-compatible servers, set `OPENAI_COMPAT_API_KEY` if required by that server.

For frontend development, run `npm run dev` from `onemind/` in another terminal. Vite serves the frontend on its development port and proxies `/api` requests to FastAPI on port 8000. Re-run `npm run build` after frontend changes when testing through FastAPI.

### Health checks

- Sidebar status says **Ollama connected** when the Ollama tags endpoint responds.
- The RAG tab shows whether the configured embedding model is installed.
- `GET /api/status` reports API, database, Ollama, embedding model, and whether ChatGPT/Claude environment credentials are present. It reports credential presence, never the secret value.

---

## 12. Suggested Interview Demo (8–12 minutes)

1. **Frame the problem (1 minute):** Show the product goal: inspectable multi-model workflows rather than another chat-only wrapper.
2. **Compare local models (2 minutes):** Ask one question, switch models, explain context handoff and where the payload is visible.
3. **Show RAG grounding (2 minutes):** Paste a short refund policy. Ask a question whose answer appears in one passage. Expand the citation and point to the exact text.
4. **Show policy drift (2 minutes):** Add a second policy with a conflicting deadline. Run Policy Drift Scanner and inspect both clauses. Explain why this is a human review aid.
5. **Show evaluation (2 minutes):** Run both local models on the same small task with a reference. Use rotating peer judges and explain why no model scores itself.
6. **Close on engineering choices (1–3 minutes):** Discuss provider adapters, SQLite, local embeddings, failure records, retrieval limitations, and the next measurable quality improvement.

Use a short, deterministic sample policy and simple arithmetic or extraction tasks for the live demo. A demo should show both a successful path and one limitation intentionally, rather than relying on a difficult open-ended prompt.

---

## 13. Interview Questions and Talking Points

### “What is technically interesting here?”

The app connects model routing, conversation context, local vector retrieval, citation-aware generation, model judging, and persistence behind replaceable service/provider boundaries. It is not just a UI that sends a prompt to one vendor.

### “How do you prevent hallucinations in RAG?”

The system retrieves passages, labels them, tells the model to answer only from the excerpts, asks for citations, and tells it to disclose missing evidence. The UI exposes the source excerpts. This improves traceability but does not guarantee truth: retrieval can miss evidence and the model can misuse or omit citations. I would add a minimum retrieval threshold, citation verification, and a labeled evaluation set next.

### “Why store embeddings in SQLite?”

The project is local-first and currently targets a small personal corpus. JSON vectors plus cosine scan keep the implementation transparent and dependency-light. It scales linearly, so I would move to an ANN/vector index once retrieval latency or corpus size demonstrates the need.

### “How do you evaluate generative answers?”

Each candidate receives the same prompt. A separate judge scores four dimensions against an explicit reference answer. Peer mode distributes judging across other selected models and avoids self-judging. This reduces one source of bias but does not eliminate judge preference, verbosity bias, or prompt sensitivity. Human-rated examples and model-specific calibration are still needed.

### “How does the app handle provider differences?”

A common gateway dispatches to provider adapters. The adapters own endpoint URLs, headers, request payload formats, response extraction, and token usage normalization. For example, Anthropic system instructions are separated from its conversation messages.

### “What is persisted?”

SQLite stores model registrations, conversations/messages, provider-call telemetry and context payloads, document chunks and vectors, RAG query/source history, and evaluation runs/results. Provider secrets are read from environment variables, not stored in the database.

### “What would you improve before production?”

Authentication/authorization, database encryption and retention controls, structured migrations, OCR and ingestion limits, retrieval thresholds and hybrid search, citation validation, evaluation datasets, rate limiting, async long-running jobs, robust provider retries/timeouts, and audit/privacy controls. The current UI says local-first, but a selected hosted model receives the prompt or retrieved excerpts.

---

## 14. Resume-Ready Project Description

### Short version

**oneMind — Local-First Multi-Model AI Workspace**
Built a React and FastAPI application for multi-provider conversations, local document RAG with source citations, cross-document policy conflict review, and LLM-as-judge evaluation. Persisted chats, embeddings, evidence, and model scores in SQLite; added Ollama, ChatGPT, Claude, and OpenAI-compatible adapters.

### Achievement bullets (edit to match your own contribution and verified metrics)

- Designed provider adapters behind a shared gateway to route chat requests across Ollama, OpenAI, Anthropic, and OpenAI-compatible APIs without coupling business services to vendor payload formats.
- Implemented local document ingestion and RAG using page-aware PDF extraction, overlapping chunks, Ollama embeddings, cosine ranking, citation-labeled context, and persistent source history.
- Built a policy drift review workflow that narrows cross-document clause candidates by semantic similarity before LLM-assisted conflict classification.
- Implemented repeatable LLM-as-judge evaluation with a reference answer, four scoring dimensions, persistent results, and peer cross-judging that prevents self-scoring.
- Added context/run observability for payloads, latency, tokens, provider errors, and model switches; built a responsive React interface for these workflows.

Do not claim production accuracy, reduced hallucinations by a measured percentage, or support for a model/provider you have not personally tested. Add quantitative performance claims only after you run a repeatable benchmark and record the methodology.

---

## 15. Verification Performed

The current local implementation was exercised end to end during preparation of this guide:

- The React/Vite production build completed successfully.
- Python modules compiled, and FastAPI health, model, conversation, RAG, and evaluation routes responded successfully.
- The local `nomic-embed-text` model embedded uploaded/pasted text; a real local chat model answered a RAG question with a source citation.
- Two local chat models completed a peer cross-judge evaluation, producing scores for both answers without self-judging.
- The browser workflow exercised document ingestion, citation display, policy conflict scanning, evaluation history, and model onboarding.
- The responsive UI was checked at 320px with no horizontal page overflow and no browser console errors.

OpenAI and Anthropic provider registration and request formatting were checked, but live ChatGPT/Claude API calls were not made because API credentials were not configured in the environment.

---

## 16. Limitations and Responsible Use

- This is a single-user prototype with no login, team boundaries, or authorization layer. Keep it on localhost or a trusted environment.
- SQLite data is local but not encrypted by the app. Protect the machine and database file.
- Hosted model providers receive the prompt, conversation context, or retrieved excerpts needed for their response. Local embeddings do not mean every part of a workflow is local.
- PDF support extracts embedded text; it does not perform OCR on scanned images.
- The Policy Drift Scanner can miss conflicts or flag harmless differences. It should not be used as automatic legal/compliance approval.
- LLM-as-judge scores are subjective model outputs, not objective ground truth.
- RAG similarity values are not answer-confidence scores, and the current retriever has no reject threshold.
- Long-running model calls are synchronous HTTP requests; production deployments need job handling, cancellation, limits, and stronger retries.

These limitations are useful to discuss in interviews: they demonstrate that a working prototype and a production assurance system have different requirements.

---

## 17. Glossary

- **Adapter:** Provider-specific code that translates a common internal request into a vendor API request and normalizes its response.
- **Embedding:** A numeric vector representing text in a semantic space.
- **Cosine similarity:** A geometric score used here to rank document chunks relative to a question or another clause.
- **Chunk:** A segment of document text that is embedded and retrieved independently.
- **RAG:** Retrieval-augmented generation; retrieve evidence first, then include it in a generation request.
- **Citation label:** A temporary source marker such as `[S1]` linking an answer to a retrieved passage.
- **LLM-as-judge:** Using a language model to score another model's response against criteria or a reference.
- **Peer cross-judge:** A strategy where each model's answer is rated by other selected models, not by itself.
- **Policy drift:** Divergence between similar policy passages across documents or versions.

---

## 18. One-Sentence Summary

oneMind is a local-first, inspectable AI workspace that routes conversations across models, grounds document answers in cited evidence, surfaces possible policy conflicts, and compares model quality with explicit judge workflows.

---

## 19. Detailed Code Flow: Application Startup

This section traces what actually happens at runtime, from a browser click to the implementation that handles it. It is intended as a source-reading map: keep the guide open beside the repository and follow each file in order.

### 19.1 Browser boot and first data load

1. `frontend/index.html` contains the root element and points to `frontend/src/main.jsx`.
2. `main.jsx` calls React `createRoot(...)` and renders `App` inside `React.StrictMode`.
3. `App.jsx` initializes state for models, conversations, selected model, active workspace tab, status, loading, and errors.
4. The initial `useEffect` issues three concurrent requests: `GET /api/convos`, `GET /api/models`, and `GET /api/status`.
5. On success, the UI stores the model/conversation arrays, selects the first available model, and renders the Ollama/database connection state. If one request fails, the UI shows an error rather than silently pretending the backend is ready.
6. FastAPI serves the built `static/index.html` at `/` and mounts `static/assets/` at `/assets`. During frontend development, Vite serves `frontend/` and proxies `/api` requests to FastAPI.

### 19.2 Register a model

```text
User clicks Add a model
      -> App.jsx opens the model dialog
      -> user selects provider and enters display name + provider model ID
      -> POST /api/models (JSON: name, model, kind, url)
      -> FastAPI validates NewModel and checks provider kind / required URL
      -> ModelRepo.save writes the model row to SQLite
      -> frontend GET /api/models refreshes the selector
      -> new model becomes selectable for chat, RAG, scanning, or evaluation
```

Provider secrets do not travel in this JSON request. `ChatGPTProvider` reads `OPENAI_API_KEY` from the backend process environment; `ClaudeProvider` reads `ANTHROPIC_API_KEY`; the OpenAI-compatible adapter reads `OPENAI_COMPAT_API_KEY`. If a required key is absent, the adapter returns a clear configuration error when a request is attempted. Ollama models are discovered from its tags endpoint and inserted into the models table if missing.

### 19.3 Send a normal chat message

```text
Composer submit / Enter key
      -> App.jsx sendMessage(text)
      -> if no active conversation: POST /api/convos creates one
      -> POST /api/convos/{cid}/chat with text + selected model + city
      -> main.chat resolves model_row(name) from SQLite
      -> ChatService.send loads conversation metadata and ordered messages
      -> ContextBuilder.build decides summary, recent tail, switch note, enrichment
      -> Gateway.chat dispatches to the provider adapter selected by row.kind
      -> provider HTTP request returns a normalized Reply(text, input_tokens, output_tokens)
      -> ChatRepo.add_run stores payload, duration, token counts, or error
      -> ChatRepo.add_message stores user and assistant messages
      -> first turn renames the conversation from the opening prompt
      -> frontend GETs conversation detail + refreshes list
      -> React renders Markdown messages and updated history
```

If the provider call raises, `ChatService` still records the failed attempt in `runs` with its context payload, elapsed time, and error, then raises a runtime error that FastAPI maps to HTTP 502. User/assistant messages are only inserted after a successful reply, so a failed provider call does not appear as a completed exchange.

### 19.4 Build context and summarize long conversations

`app/context.py` owns this decision. `ContextBuilder.build` finds the model name on the most recent assistant message. A different selected model is treated as a switch and adds a handoff note. It then asks `Summarizer.update` to decide whether old history should be compacted.

The current policy has a recent-tail constant `KEEP = 8`:

- If there are eight or fewer unsummarized messages, keep them as-is.
- If there are more than eight, summarize only when the model switched or the unsummarized tail grows beyond twelve messages.
- The older prefix is passed to the selected model with the previous summary and instructions to preserve facts, numbers, places, decisions, and open questions in fewer than 150 words.
- A successful summary and its last-covered message ID (`upto`) are saved on the conversation row. Only the newest eight messages are included as the recent tail.
- If summary generation fails, the previous summary and full unsummarized tail are retained for this request. The chat continues rather than failing just because compaction failed.

The finished payload is `[system message, recent history..., current user message]`. Enrichers can add data to the system context. The payload is serialized in the `runs` row so the Context tab can show exactly what was sent.

### 19.5 Ingest a PDF, TXT, Markdown file, or pasted text

```text
RagWorkspace.jsx selects/creates a named RAG system, then file/paste form
      -> file path sends multipart FormData including space_id; pasted text sends JSON + space_id
      -> POST /api/rag/documents/upload or POST /api/rag/documents/text
      -> main.py validates extension and reads at most 15 MB + 1 byte
      -> PDF: pypdf extracts (page_number, text) per page; text file: UTF-8 decode
      -> RagService.add_document loads this workspace's saved configuration
      -> split_pages uses configured chunk_size/chunk_overlap
      -> RagService._embed batches at most 32 chunk texts
      -> OllamaProvider.embed calls POST {OLLAMA_URL}/api/embed with workspace embedding_model
      -> response count and vector finiteness are checked
      -> RagRepo inserts document metadata scoped by rag_space_id and each chunk/vector
      -> frontend refreshes GET /api/rag/documents?space_id=... and displays chunk count
```

`rag_spaces` stores the editable name, description, chunk size/overlap, top-k, minimum similarity, embedding model, default answer model, and system prompt. `General Knowledge` is seeded for existing installations; old unscoped documents are assigned to it by startup migration. PDF page numbers are kept with chunks; pasted text and TXT/Markdown files currently use a null or single-page location. Chunk setting edits apply to later uploads, not previously indexed chunks. An embedding model cannot be switched while documents remain indexed, because vectors from different embedding spaces must not be compared. Unsupported extensions return 415, files larger than 15 MB return 413, unreadable/empty text returns a client error, and embedding failures return 502.

### 19.6 Ask a question with RAG

```text
RagWorkspace.jsx submits question + selected workspace + answer model
      -> POST /api/rag/ask
      -> main.ask_rag loads workspace config and resolves configured/selected model row
      -> RagService.ask validates question and confirms that workspace has indexed chunks
      -> local Ollama embeds the question using that workspace's embedding_model
      -> RagRepo.chunks loads only that workspace's text, vectors, and metadata
      -> cosine similarity ranks chunks; min_similarity filters; top_k limits results
      -> configured system_prompt and passages S1, S2, ... form grounded answer context
      -> Gateway.chat calls the selected answer model
      -> RagRepo.save_query stores rag_space_id, question, model, answer, sources, latency
      -> API returns answer + source titles, filenames, pages, text, similarity values
      -> React renders answer and expandable citations in the selected workspace
```

Cosine similarity is computed directly in Python as:

```text
similarity(a, b) = dot(a, b) / (sqrt(dot(a, a)) * sqrt(dot(b, b)))
```

This is exact ranking over every chunk in the selected workspace, not approximate-nearest-neighbor search. The displayed similarity is not a probability. Each workspace configures top-k and a minimum similarity threshold; if no passage meets the threshold, the model receives no evidence and the saved system prompt instructs it to disclose insufficient evidence. Citation markers are requested in the prompt but the backend does not currently verify that every marker exists or supports the associated claim.

### 19.7 Scan policy documents for drift

```text
RagWorkspace.jsx Scan for conflicts in selected RAG system
      -> POST /api/rag/scan?judge={registered_model_name}&space_id={id}
      -> route resolves the judge model row
      -> RagService.scan_conflicts loads only the selected workspace's chunks
      -> keep most recent 240 chunks
      -> build only cross-document pairs with cosine similarity >= 0.55
      -> sort candidate pairs by similarity; ask the judge to inspect at most eight
      -> judge is asked for JSON: conflict boolean, severity, reason
      -> _parse_conflict rejects malformed responses and normalizes severity
      -> API returns both original passages, file/page metadata, reason, severity
      -> UI renders them side-by-side for a human reviewer
```

The scanner is deliberately a candidate-generation plus classification workflow. The embedding threshold aims to avoid asking the judge to compare unrelated text. The judge cannot see every possible pair, and an LLM classification is not a legal/compliance decision. A scan result is not persisted as a separate scan record in the current schema.

### 19.8 Evaluate models with a fixed judge or rotating peers

```text
EvaluationWorkspace.jsx collects mode, prompt, reference, candidates, strategy
      -> POST /api/evaluations
      -> main.evaluate_models resolves the candidate/judge rows
      -> chat mode: candidate receives prompt directly
         RAG mode: candidate runs against selected RAG workspace; sources are retained
      -> EvaluationService creates eval_runs record with type and optional rag_space_id
      -> for each candidate, judge sees task + reference + candidate answer
         plus retrieved evidence in RAG mode
      -> single mode: one different judge scores it
             peer mode: each other selected model scores it; the author is excluded
      -> validate four 1-5 scores for chat or five for RAG (adds groundedness)
      -> average reviewer scores per dimension; average dimensions for overall score
      -> save answer, scores, RAG sources, reasoning, and errors to eval_results
      -> return result cards; GET /api/evaluations loads saved history later
```

The dimensions are correctness, relevance, completeness, and instruction-following; RAG mode also scores groundedness against retrieved passages and citation use. Each run stores its chat/RAG type and workspace ID, and each RAG candidate result stores its retrieved source passages. In peer mode, if three models are selected, each answer receives two independent model ratings; per-dimension values are averaged. A candidate failure or malformed judge JSON is recorded as an error for that candidate instead of presenting a fabricated score. The current service processes calls sequentially, so peer mode costs more time and tokens as the number of models grows.

### 19.9 Conversation utility workflows

**Switch Test:** `App.jsx` posts to `/api/convos/{id}/switch-test`. `SwitchTest.run` finds prior user/assistant pairs, takes up to five recent questions, calls the selected candidate model with the nearby history, then asks a judge to compare the original and new answer. Results are returned to the Activity view; this feature does not currently create a saved evaluation-run record.

**Fork:** The assistant-message action posts to `/api/convos/{cid}/fork/{mid}`. `ChatService.fork` creates a conversation titled `Fork: ...` and copies the original messages with IDs through the selected assistant message. Later messages are not copied.

**Import:** The browser reads the selected JSON file and posts its decoded content to `/api/import`. `Importer.run` selects the ChatGPT parser when a record contains `mapping`, or the Claude parser when it contains `chat_messages`. Source IDs are recorded in `imports`; already imported messages are deduplicated by role and content.

**Export:** Links call `/api/export` with a format and optional conversation ID. `Exporter.data` reads conversation/message rows; `Exporter.markdown` formats those rows as a transcript. JSON export returns structured data; Markdown export returns a text attachment.

**Weather enrichment:** The request includes the city input. `WeatherEnricher` activates only if the prompt matches its weather-related keyword expression. It calls Open-Meteo geocoding and forecast endpoints and adds the result to the system message. If the external lookup fails, it asks the model to say that live data could not be fetched rather than guess.

### 19.10 Status, validation, and error path

`GET /api/status` tests a simple SQLite query, obtains the Ollama tags/model status, checks whether the configured embedding model is installed, and returns booleans indicating whether ChatGPT/Claude keys exist. It never returns key values.

FastAPI/Pydantic reject malformed JSON request shapes. The app maps `LookupError` to 404, `ValueError` to 400, and `RuntimeError` to 502. Upload handling additionally distinguishes unsupported file extensions (415) and oversized documents (413). Provider adapters call `raise_for_status`; their failures are surfaced to the UI and, for ordinary chat, recorded in run telemetry.

---

## 20. Technical Concepts, Explained in Context

### 20.1 Adapter and gateway pattern

OpenAI, Anthropic, Ollama, and OpenAI-compatible servers do not share identical URLs, headers, request bodies, response schemas, or token-usage fields. `Provider` describes the expected chat operation; each provider class translates the common `(model, messages)` shape to a vendor request and converts the response to `Reply`. `Gateway` selects an adapter using the persisted provider `kind`.

This is an adapter pattern: vendor-specific detail stays at the integration boundary. The gateway is a small dispatch point, not an abstraction that makes the vendors identical in every capability. Provider-specific options, streaming, tool calls, image input, and error normalization would need additional contracts if those features were introduced.

### 20.2 Dependency injection and composition root

`main.py` creates the database, repositories, Ollama client, provider gateway, and services, then injects dependencies into services. For example, `ChatService` receives a chat repository, gateway, and context builder; `RagService` receives a RAG repository, Ollama embedder, and gateway. This makes core logic testable with deterministic fakes. `main.py` is the composition root where concrete implementations are selected.

### 20.3 Repository pattern and relational persistence

`ModelRepo`, `ChatRepo`, `RagRepo`, and `EvaluationRepo` encapsulate SQL operations. Services describe use cases; repositories describe how rows are stored and read. SQLite uses separate connections per `Database.run`, parameterized SQL for values, and Python serialization for nested payload/source/vector data. This is intentionally small, but a production migration path would use a migration framework and explicit foreign keys/transactions for multi-row operations.

### 20.4 RAG pipeline

RAG means retrieval-augmented generation. It is a pipeline, not a model type:

1. **Ingest:** extract and normalize source text.
2. **Split:** form chunks small enough to retrieve independently; overlap preserves boundary context.
3. **Embed:** map each passage into a numeric semantic representation.
4. **Index:** store text, metadata, and vector together.
5. **Retrieve:** embed the question and rank passages by vector similarity.
6. **Augment:** attach the selected evidence to a prompt with answer/citation instructions.
7. **Generate:** let the chosen language model produce an answer from the supplied context.
8. **Inspect:** show evidence and persist the exact source list with the answer.

RAG quality depends on every stage. A good generator cannot cite a passage that retrieval missed; an embedding model can rank topical but non-answering passages highly; chunk boundaries can separate qualifications from the relevant rule. Useful evaluation should measure retrieval recall and citation support, not only whether an answer sounds plausible.

### 20.5 Embeddings and similarity

An embedding model maps text to a fixed-length vector where semantic neighbors tend to be geometrically closer. The app stores vectors returned by Ollama as JSON arrays, embeds each user question with the same model, and uses cosine similarity to rank them. Vectors must come from the same embedding space for comparisons to be meaningful; changing the embedding model requires re-embedding stored chunks.

The score is only a ranking feature. It is not a calibrated relevance probability, factuality score, or answer confidence. A robust next version would set a measured rejection threshold and test it against labeled questions, or add lexical/hybrid retrieval and a reranker.

### 20.6 Chunking and provenance

Chunking trades retrieval precision against context coverage. Small chunks are specific but may omit conditions; large chunks retain context but can dilute similarity. The current 1,200-character limit and 180-character overlap are fixed heuristics, not tuned values. Page metadata provides basic provenance for PDF sources, while text uploads are treated as one page. Stable document IDs and passage IDs make it possible to extend citations with page/section links and source-version comparisons.

### 20.7 LLM-as-judge and cross-judging

The evaluation service turns a subjective quality request into a structured rubric and validates numeric score bounds. Separate dimensions make tradeoffs more visible than one free-form verdict. The fixed judge uses one model; peer mode distributes judgment among the other candidates and averages their scores.

This reduces self-rating but does not remove shared model biases, positional effects, verbosity preference, prompt sensitivity, or correlated errors. The judge sees a reference answer, but that reference may itself be incomplete. A serious benchmark should use task-specific rubrics, randomized/blinded answer labels, multiple human-rated examples, agreement statistics, and calibration by task type.

### 20.8 HTTP API, Pydantic, and multipart uploads

The browser and FastAPI communicate over same-origin HTTP in production. JSON handles standard actions; document files use `multipart/form-data` so the file bytes and a title can travel together. Pydantic request models validate and coerce structured bodies before route logic executes. The Vite proxy makes development use the same `/api/...` paths without changing frontend code.

### 20.9 React state and user interaction

`App.jsx` owns shared navigation, model selection, conversation selection, status, and provider-dialog state. `RagWorkspace.jsx` and `EvaluationWorkspace.jsx` own their form/results state. Controlled inputs keep visible text and React state synchronized; `useEffect` loads backend data on mount and when model lists change. Each async action marks a busy state, reports failures, and refreshes persisted data after success. Vite compiles JSX/CSS and emits static hashed assets for FastAPI to serve.

### 20.10 Observability and error handling

Chat `runs` record model, reason, exact context payload, latency, token counts, error, and creation time. RAG queries store their source objects and latency. Evaluations store the prompt/reference/judge strategy plus each model answer, score dimensions, reasoning, and error. These are product-level audit/diagnostic records, not a full telemetry stack: there are no traces, metrics exporter, request IDs, retention policy, or secret redaction pipeline yet.

### 20.11 Local-first privacy boundary

Ollama inference and embedding requests target the local Ollama HTTP service by default. The SQLite database is a local file. If a hosted provider is selected for chat, RAG answer generation, conflict judging, or evaluation, the relevant prompts and document excerpts are sent to that provider. “Local-first” therefore describes defaults and storage location, not a guarantee that every workflow is offline. The app needs authentication, encryption, retention controls, and a clear data policy before shared or internet-facing deployment.

---

## 21. Interview Walkthrough: Trace a Request in the Repository

### Trace an ordinary chat request

1. Open `frontend/src/App.jsx`; find `sendMessage` and note when it creates a conversation versus reuses `conversationId`.
2. Follow its `fetch` helper to `POST /api/convos/{id}/chat`.
3. Open `app/main.py`; inspect `chat`, then `model_row` to see registration lookup and unknown-model behavior.
4. Open `app/services.py`; follow `ChatService.send` and identify where it loads history, builds context, calls the gateway, records run telemetry, and inserts messages.
5. Open `app/context.py`; inspect the model-switch detection, `Summarizer.update`, weather enrichment, and final messages array.
6. Open `app/providers.py`; follow `Gateway.chat` to the chosen provider’s HTTP adapter and normalized `Reply`.
7. Open `app/db.py`; inspect the repositories and the `runs`/`messages` inserts.
8. Return to `App.jsx`; see how the conversation detail is reloaded and rendered.

### Trace a document from upload to cited answer

1. Open `frontend/src/RagWorkspace.jsx`; compare `uploadFile` and `addText`, then find `ask`.
2. In `app/main.py`, inspect the multipart/text routes and `save_rag_document`.
3. In `app/rag.py`, follow `add_document` -> `split_pages` -> `_embed`.
4. In `app/providers.py`, inspect `OllamaProvider.embed` and its `/api/embed` payload.
5. In `app/db.py`, inspect `RagRepo.add_document`, `add_chunks`, and `chunks`.
6. Return to `RagService.ask`: question embedding -> cosine sort -> five sources -> citation-labeled prompt -> gateway -> saved query.
7. Back in `RagWorkspace.jsx`, inspect how source metadata becomes expandable citation cards.

### Trace a peer evaluation

1. In `EvaluationWorkspace.jsx`, inspect the `PEER_JUDGE` value, selected candidates, and `runEvaluation` request body.
2. In `app/main.py`, inspect `evaluate_models`; `__peers__` maps selected model rows into both candidate and reviewer pools.
3. In `app/evaluation.py`, follow `EvaluationService.run`: answer generation, reviewer exclusion by model name, JSON score parsing, averaging, and per-candidate error capture.
4. In `app/db.py`, inspect `EvaluationRepo.create_run`, `add_result`, and `history`.
5. Back in the React component, inspect score cards and history rendering.

When explaining a feature in an interview, state the user problem, trace one request through these layers, identify the important boundary (provider, retrieval, or persistence), explain one failure mode, then name one evidence-based improvement. This shows both product reasoning and code-level ownership.

---

## 22. Feature-to-Code Quick Reference

| Feature | Frontend entry | HTTP route | Main implementation | Persistent data |
| --- | --- | --- | --- | --- |
| Add/list model | `App.jsx` model dialog | `POST/GET /api/models` | `main.py`, `ModelRepo`, provider registry | `models` |
| Chat | `App.jsx` `sendMessage` | `POST /api/convos/{id}/chat` | `ChatService`, `ContextBuilder`, `Gateway` | `convos`, `messages`, `runs` |
| Context and summary | Context tab | `GET /api/convos/{id}` | `Summarizer`, `ContextBuilder` | `convos.summary/upto`, `runs.payload` |
| Document ingest | `RagWorkspace.jsx` upload/paste | `POST /api/rag/documents/...` | `PdfReader`, `RagService.add_document` | `rag_documents`, `rag_chunks` |
| Cited RAG answer | `RagWorkspace.jsx` `ask` | `POST /api/rag/ask` | `RagService.ask`, `OllamaProvider.embed`, `Gateway` | `rag_queries` |
| Policy drift scan | `RagWorkspace.jsx` `scanPolicies` | `POST /api/rag/scan` | `RagService.scan_conflicts`, judge provider | No scan-history table yet |
| Model/RAG evaluation | `EvaluationWorkspace.jsx` `runEvaluation` | `POST /api/evaluations` | `EvaluationService.run` / `run_rag` | `eval_runs`, `eval_results`, sources |
| Switch Test | `App.jsx` `runSwitchTest` | `POST /api/convos/{id}/switch-test` | `SwitchTest.run` | Returned to UI, not separately persisted |
| Fork | Assistant message action | `POST /api/convos/{cid}/fork/{mid}` | `ChatService.fork` | New `convos` and copied `messages` |
| Import | `App.jsx` `importHistory` | `POST /api/import` | `Importer`, `ChatGPTParser`, `ClaudeParser` | `imports`, `convos`, `messages` |
| Export | Export links | `GET /api/export` | `Exporter` | Reads conversation tables |
| Health | Sidebar refresh/status | `GET /api/status` | `main.status`, `OllamaProvider.status` | Read-only checks |
