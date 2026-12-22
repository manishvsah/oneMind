"""One parser per export format. Each yields (source_id, title, [(role, text, model)])."""

class ChatGPTParser:
    def matches(self, c): return "mapping" in c
    def parse(self, c):
        node, out = c.get("current_node"), []
        while node:
            item = c["mapping"][node]; m = item.get("message")
            if m and m["author"]["role"] in ("user", "assistant"):
                text = "\n".join(p for p in m["content"].get("parts", []) if isinstance(p, str)).strip()
                if text: out.append((m["author"]["role"], text, "chatgpt"))
            node = item.get("parent")
        return f"chatgpt:{c.get('conversation_id') or c.get('id')}", c.get("title"), out[::-1]

class ClaudeParser:
    def matches(self, c): return "chat_messages" in c
    def parse(self, c):
        out = [("user" if m["sender"] == "human" else "assistant", m["text"], "claude")
               for m in c["chat_messages"] if m.get("text")]
        return f"claude:{c['uuid']}", c.get("name"), out

class Importer:
    def __init__(self, chats, parsers): self.chats, self.parsers = chats, parsers
    def run(self, conversations):
        added = skipped = 0
        for c in conversations:
            parser = next((p for p in self.parsers if p.matches(c)), None)
            if not parser:
                skipped += 1; continue
            source, title, messages = parser.parse(c)
            cid = self.chats.imported(source)
            if cid is None:
                cid = self.chats.create(title or "Imported conversation")
                self.chats.mark_imported(source, cid)
            have = {(m["role"], m["content"]) for m in self.chats.messages(cid)}
            for role, text, model in messages:
                if (role, text) not in have:
                    self.chats.add_message(cid, role, text, model); added += 1
        return {"messages_added": added, "conversations_skipped": skipped}
