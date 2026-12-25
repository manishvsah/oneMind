# oneMind

Local multi-model chat. Start a conversation with one model, switch to another, and carry on.

## Run
1. Check your models: `ollama list`
2. Add a second one: `ollama pull llama3.2` (about 2 GB), or `ollama pull qwen3.5:4b` if you don't have a Qwen model yet.
3. For document search, install the local embedding model: `ollama pull nomic-embed-text`.
4. From the workspace root, create and activate the virtual environment: `python3 -m venv .venv`, then `source .venv/bin/activate` (Windows: `.venv\\Scripts\\activate`).
5. `cd onemind`
6. Install the backend and frontend dependencies: `python -m pip install -r requirements.txt` and `npm install`.
7. Build the React frontend: `npm run build`.
8. Start the app: `python -m uvicorn app.main:app --reload`.
9. Open http://127.0.0.1:8000

Installed Ollama models appear in the dropdown automatically. "Add model" registers ChatGPT (`OPENAI_API_KEY`), Claude (`ANTHROPIC_API_KEY`), or another OpenAI-compatible server (`OPENAI_COMPAT_API_KEY`). Set provider keys in the shell environment before starting the server; keys are not stored in SQLite. Never commit keys to the repository.

For frontend development, run `npm run dev` from `onemind/` in a second terminal; Vite proxies API requests to FastAPI on port 8000.

## Knowledge workspace and evaluation

The RAG tab supports multiple named RAG systems. Each system saves its own documents, embedding model, default answer model, chunk size/overlap, top-k, similarity threshold, and system instructions. Configuration is editable and stored in SQLite. PDF, TXT, Markdown, and pasted text are chunked and embedded locally with Ollama's `nomic-embed-text`; each system retrieves only its own passages. Chunking changes apply to new documents; changing the embedding model requires re-indexing existing documents. Answers show citations and PDF pages when available. If a hosted answer model is selected, the question and retrieved excerpts are sent to that provider.

The Policy Drift Scanner compares semantically similar clauses within the selected RAG system and asks a selected model to flag potential contradictions. Treat results as a review queue, not a compliance determination. The Evaluate tab supports ordinary model evaluation and RAG evaluation. RAG evaluation runs candidates against a selected saved RAG system, compares answers with a reference, and scores correctness, relevance, completeness, instruction-following, and source groundedness. Retrieved evidence and scores are saved with the run. Choose one independent judge or peer cross-judging; no model judges its own answer.

## Architecture

```mermaid
flowchart TD
  UI[Web UI] --> API[FastAPI]
  API --> CB[Context builder]
  CB --> DB[(SQLite)]
  CB -->|weather words| W[Open-Meteo]
  CB --> AD[Model adapter]
  AD --> O[Ollama models]
  AD --> C[OpenAI-compatible servers]
  AD --> DB
```

### One message
```mermaid
sequenceDiagram
  User->>API: question + chosen model
  API->>SQLite: load history and summary
  API->>API: detect switch, summarise old messages if long
  API->>Model: system + summary + recent messages + question
  Model-->>API: answer
  API->>SQLite: save messages and run metrics
```

## What is sent as context
| Case | Sent |
| --- | --- |
| Same model | System note, summary (if any), recent messages, question |
| Model switched | The same, plus a handoff note naming the previous model |

Up to 8 messages: everything is sent. Beyond that, older ones are folded into a summary on a model switch, or once there are more than 12 unsummarised. The "Context sent" tab shows the exact payload of every call.

## Data
`models`, `convos` (with summary), `messages` (with model), `runs` (payload, latency, tokens, error).

## API
`GET/POST /api/models`, `GET/POST /api/convos`, `GET /api/convos/{id}`, `POST /api/convos/{id}/chat`, `GET /api/export?fmt=json|md&cid=ID` (omit cid for all).

## Weather
Models have no live data. If a question mentions weather, temperature or rain, the app looks up the city in the box on Open-Meteo (free, no key, non-commercial use). That needs internet; only the city name is sent. A follow-up without those words relies on the history.

## Code layout (SOLID)
| File | Single job |
| --- | --- |
| `app/db.py` | Storage |
| `app/providers.py` | Model providers, one class each |
| `app/context.py` | Summary, weather, context building |
| `app/services.py` | Chat, fork, Switch Test, export |
| `app/importers.py` | ChatGPT and Claude parsers |
| `app/main.py` | Wiring and routes |
| `static/index.html` | UI |

New providers, enrichers and parsers are added as new classes and registered in `main.py`.

## Import, fork, Switch Test
Import takes `conversations.json` from a ChatGPT or Claude export. Fork copies a chat up to an answer. Switch Test replays up to 5 past questions on the selected model, judged by another model.

`OPENAI_COMPAT_API_KEY` sets the key for OpenAI-compatible servers (one key for all).

## Not built
Login and team sharing, streaming, side-by-side compare. Keep it on localhost.
