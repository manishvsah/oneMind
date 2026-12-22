"""One class per provider type. Add a provider by adding a class and registering it."""
import os
from dataclasses import dataclass
from typing import Protocol
import httpx

@dataclass
class Reply:
    text: str
    in_tok: int = 0
    out_tok: int = 0

class Provider(Protocol):
    def chat(self, model: str, url: str, messages: list) -> Reply: ...

class OllamaProvider:
    def __init__(self, default_url): self.default_url = default_url
    def chat(self, model, url, messages):
        r = httpx.post(f"{(url or self.default_url).rstrip('/')}/api/chat", timeout=600, json={
            "model": model, "messages": messages, "stream": False, "think": False, "options": {"num_ctx": 8192}})
        r.raise_for_status(); d = r.json()
        return Reply(d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0))
    def status(self):
        try:
            response = httpx.get(f"{self.default_url}/api/tags", timeout=3)
            response.raise_for_status()
            tags = response.json().get("models", [])
            names = [t["name"] for t in tags]
            embedding_model = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
            return {"connected": True, "models": [name for name in names if "embed" not in name],
                    "embedding_model": embedding_model,
                    "embedding_ready": any(name == embedding_model or name.split(":")[0] == embedding_model for name in names)}
        except Exception:
            return {"connected": False, "models": [],
                    "embedding_model": os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
                    "embedding_ready": False}

    def installed(self):
        return self.status()["models"]

    def embed(self, texts, model):
        response = httpx.post(f"{self.default_url}/api/embed", timeout=120,
                              json={"model": model, "input": texts})
        response.raise_for_status()
        embeddings = response.json().get("embeddings", [])
        if len(embeddings) != len(texts):
            raise RuntimeError("Ollama returned an unexpected number of embeddings")
        return embeddings

class OpenAICompatibleProvider:
    def chat(self, model, url, messages):
        key = os.getenv("OPENAI_COMPAT_API_KEY")
        r = httpx.post(f"{url.rstrip('/')}/v1/chat/completions", timeout=600,
                       headers={"Authorization": f"Bearer {key}"} if key else {},
                       json={"model": model, "messages": messages})
        r.raise_for_status(); d = r.json(); u = d.get("usage", {})
        return Reply(d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

class ChatGPTProvider:
    def chat(self, model, url, messages):
        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("Set OPENAI_API_KEY to use ChatGPT models")
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=600,
                       headers={"Authorization": f"Bearer {key}"},
                       json={"model": model, "messages": messages})
        r.raise_for_status(); d = r.json(); u = d.get("usage", {})
        return Reply(d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

class ClaudeProvider:
    def chat(self, model, url, messages):
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("Set ANTHROPIC_API_KEY to use Claude models")
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        conversation = [{"role": m["role"], "content": m["content"]}
                        for m in messages if m["role"] != "system"]
        payload = {"model": model, "max_tokens": 4096, "messages": conversation}
        if system:
            payload["system"] = system
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=600,
                       headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, json=payload)
        r.raise_for_status(); d = r.json(); u = d.get("usage", {})
        text = "\n".join(block["text"] for block in d.get("content", []) if block.get("type") == "text")
        return Reply(text, u.get("input_tokens", 0), u.get("output_tokens", 0))

class Gateway:
    def __init__(self, providers: dict[str, Provider]): self.providers = providers
    def chat(self, row, messages):
        return self.providers[row["kind"]].chat(row["model"], row["url"], messages)
