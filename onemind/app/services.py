"""Use cases. Dependencies are injected."""
import json, time

class ChatService:
    def __init__(self, chats, gateway, builder): self.chats, self.gateway, self.builder = chats, gateway, builder
    def send(self, cid, row, text, city):
        convo, history = self.chats.get(cid), self.chats.messages(cid)
        start = time.time()
        context, reason = self.builder.build(convo, history, row, text, city)
        try:
            reply = self.gateway.chat(row, context)
        except Exception as e:
            self.chats.add_run(cid, row["name"], reason, json.dumps(context), int((time.time()-start)*1000), 0, 0, str(e))
            raise RuntimeError(f"{row['name']} failed: {e}")
        self.chats.add_run(cid, row["name"], reason, json.dumps(context), int((time.time()-start)*1000), reply.in_tok, reply.out_tok, "")
        self.chats.add_message(cid, "user", text, row["name"])
        self.chats.add_message(cid, "assistant", reply.text, row["name"])
        if not history: self.chats.rename(cid, text[:50])
        return reply.text

    def fork(self, cid, mid):
        new = self.chats.create("Fork: " + self.chats.get(cid)["title"])
        for m in self.chats.messages(cid):
            if m["id"] <= mid: self.chats.add_message(new, m["role"], m["content"], m["model"])
        return new

class SwitchTest:
    """Replays past questions on a candidate model and has a judge compare."""
    def __init__(self, chats, gateway): self.chats, self.gateway = chats, gateway
    def run(self, cid, candidate, judge, limit=5):
        h = self.chats.messages(cid)
        turns = [i for i in range(len(h) - 1) if h[i]["role"] == "user" and h[i+1]["role"] == "assistant"]
        results = []
        for i in turns[-limit:]:
            ctx = [{"role": m["role"], "content": m["content"]} for m in h[max(0, i-KEEP_TEST):i+1]]
            new = self.gateway.chat(candidate, ctx).text
            verdict = self.gateway.chat(judge, [{"role": "user", "content":
                "Compare two answers. Start with BETTER, SAME or WORSE (rating B against A), then one short reason.\n"
                f"Question: {h[i]['content']}\nA: {h[i+1]['content']}\nB: {new}"}]).text
            results.append({"question": h[i]["content"], "old": h[i+1]["content"], "new": new, "verdict": verdict})
        return results

KEEP_TEST = 8

class Exporter:
    def __init__(self, chats): self.chats = chats
    def data(self, cid=0):
        convos = [self.chats.get(cid)] if cid else self.chats.list()
        return [{**c, "messages": self.chats.messages(c["id"])} for c in convos]
    def markdown(self, cid=0):
        return "\n---\n\n".join(f"# {c['title']}\n\n" + "".join(
            f"**{'You' if m['role']=='user' else m['model']}:** {m['content']}\n\n" for m in c["messages"])
            for c in self.data(cid))
