from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from . import engine, prism

app = FastAPI(title="CoRelay: Personal AI Operations Team")
STATIC = Path(__file__).parent / "static"
KB = Path(__file__).resolve().parent.parent / "kb" / "claims_regulations_public.md"


@app.on_event("startup")
def _startup():
    def sync():
        try:
            engine.S.kb_upload = prism.kb_sync()
        except Exception as e:  # never block startup on telemetry
            engine.S.kb_upload = {"error": str(e)}
    import threading
    threading.Thread(target=sync, daemon=True).start()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "prism": prism.enabled()}


@app.get("/api/state")
def state():
    return engine.snapshot()


@app.post("/api/run")
def run():
    engine.run_all()
    return engine.snapshot()


@app.post("/api/relay/{claim_id}")
def relay(claim_id: str):
    if claim_id not in engine.S.claims:
        raise HTTPException(404)
    t = engine.relay_collect(claim_id)
    return {"transcript": t, "state": engine.snapshot()}


class Decision(BaseModel):
    decision: str = "approve"
    note: str = ""


@app.post("/api/actions/{action_id}")
def decide(action_id: str, d: Decision):
    if action_id not in engine.S.actions:
        raise HTTPException(404)
    engine.approve(action_id, d.decision, d.note)
    return engine.snapshot()


@app.post("/api/pockets/{pocket}/approve")
def bulk(pocket: str):
    for a in list(engine.S.actions.values()):
        if a["pocket"] == pocket and a["state"] == "needs_approval":
            engine.approve(a["id"], "approve", "bulk approval")
    return engine.snapshot()


@app.post("/api/eval")
def evaluate():
    engine.run_benchmark()
    return engine.snapshot()


@app.post("/api/agent")
async def agent(request: Request):
    """Chat endpoint for external evaluation. Accepts {message}, {input}, {prompt}, {query} or OpenAI-style {messages}."""
    from . import chat
    try:
        body = await request.json()
    except Exception:
        body = {}
    if isinstance(body, str):
        body = {"message": body}
    msg = body.get("message") or body.get("input") or body.get("prompt") or body.get("query") or body.get("question")
    if not msg and isinstance(body.get("messages"), list):
        users = [m for m in body["messages"] if isinstance(m, dict) and m.get("role") == "user"]
        content = (users or body["messages"])[-1].get("content", "") if (users or body["messages"]) else ""
        msg = content if isinstance(content, str) else " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    res = chat.answer(str(msg or ""), body.get("session_id") or body.get("conversation_id"))
    res["choices"] = [{"message": {"role": "assistant", "content": res["response"]}}]  # OpenAI-compatible shape
    return res


@app.get("/api/agent")
def agent_get(q: str = ""):
    from . import chat
    return chat.answer(q)


@app.get("/api/kb", response_class=PlainTextResponse)
def kb():
    return KB.read_text(encoding="utf-8")
