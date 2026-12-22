"""Decides what a model receives."""
import re
from typing import Protocol
import httpx

KEEP = 8

class Enricher(Protocol):
    def enrich(self, text: str, city: str) -> str: ...

class WeatherEnricher:
    words = re.compile(r"\b(weather|temp|temperature|rain\w*|forecast|hot|cold|umbrella)\b", re.I)
    def enrich(self, text, city):
        if not self.words.search(text): return ""
        try:
            g = httpx.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1}, timeout=8).json()["results"][0]
            w = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
                "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "auto", "forecast_days": 2,
                "current": "temperature_2m,precipitation",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max"}).json()
            return f"Live weather for {g['name']} (Celsius): now {w['current']}; daily {w['daily']}"
        except Exception:
            return f"Live weather for {city} could not be fetched. Say so; do not guess."

class Summarizer:
    def __init__(self, gateway, chats): self.gateway, self.chats = gateway, chats
    def update(self, convo, history, row, switched):
        summary, upto = convo["summary"], convo["upto"]
        tail = [h for h in history if h["id"] > upto]
        if len(tail) <= KEEP or not (switched or len(tail) > KEEP + 4):
            return summary, tail
        old = tail[:-KEEP]
        text = "\n".join(f"{h['role']}: {h['content']}" for h in old)
        try:
            summary = self.gateway.chat(row, [{"role": "user", "content":
                "Update the summary. Keep facts, numbers, places, decisions, open questions. Under 150 words.\n"
                f"Summary: {summary or 'none'}\nNew messages:\n{text}"}]).text
        except Exception:
            return summary, tail
        self.chats.set_summary(convo["id"], summary, old[-1]["id"])
        return summary, tail[-KEEP:]

class ContextBuilder:
    def __init__(self, summarizer, enrichers): self.summarizer, self.enrichers = summarizer, enrichers
    def build(self, convo, history, row, text, city):
        last = next((h["model"] for h in reversed(history) if h["role"] == "assistant"), None)
        switched = last is not None and last != row["name"]
        reason = "first message" if last is None else f"model switched: {last} -> {row['name']}" if switched else "same model"
        summary, tail = self.summarizer.update(convo, history, row, switched)
        system = ["You are a helpful assistant in oneMind. Use the earlier conversation for follow-up questions."]
        if switched: system.append(f"Earlier replies came from another model ({last}). Continue the conversation.")
        if summary: system.append(f"Summary of earlier messages: {summary}")
        system += [extra for e in self.enrichers if (extra := e.enrich(text, city))]
        messages = [{"role": "system", "content": "\n".join(system)}]
        messages += [{"role": h["role"], "content": h["content"]} for h in tail]
        return messages + [{"role": "user", "content": text}], reason
