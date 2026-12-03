"""PRISM (Block Convey PRISMtrace) integration. If credentials are missing the app runs in local-only mode."""
import os
import time
import uuid
from pathlib import Path

try:
    from prismtrace import PRISMtrace
except Exception:  # pragma: no cover
    PRISMtrace = None

API_KEY = os.getenv("PRISMTRACE_API_KEY", "")
PROJECT_ID = os.getenv("PRISMTRACE_PROJECT_ID", "")
HOST = os.getenv("PRISMTRACE_HOST", "https://api.prism.blockconvey.com")

_pt = None
if PRISMtrace and API_KEY and PROJECT_ID:
    _pt = PRISMtrace(api_key=API_KEY, host=HOST, project_id=PROJECT_ID)

LOG = []  # local mirror of everything sent to PRISM, shown in the Evaluation view


def enabled():
    return _pt is not None


def _log(kind, **kw):
    LOG.append({"kind": kind, "ts": time.strftime("%H:%M:%S"), "sent": enabled(), **kw})
    del LOG[:-300]


def trace_step(agent, model, prompt, output, latency_ms, session_id, metadata=None):
    _log("trace", agent=agent, model=model, output=str(output)[:300], session=session_id)
    if _pt:
        _pt.trace_llm(
            model=model,
            input_messages=[{"role": "user", "content": str(prompt)[:4000]}],
            output=str(output)[:4000],
            latency_ms=int(latency_ms),
            agent_id=f"corelay-{agent.lower()}",
            agent_name=agent,
            session_id=session_id,
            metadata=metadata or {},
        )


def submit_trajectory(agent_name, steps, conversation_id, final_status="success", model="corelay-rules"):
    _log("trajectory", agent=agent_name, steps=len(steps), status=final_status, session=conversation_id)
    if not _pt:
        return {"id": f"local-{uuid.uuid4().hex[:8]}", "local": True}
    res = _pt.submit_trajectory(steps=steps, agent_name=agent_name, agent_id=f"corelay-{agent_name.lower()}",
                                conversation_id=conversation_id, model=model, final_status=final_status)
    return res or {"id": None, "error": "PRISM submit failed"}


def kb_sync():
    """Upload the public-regulation knowledge base to the PRISM project KB."""
    path = Path(__file__).resolve().parent.parent / "kb" / "claims_regulations_public.md"
    if not _pt:
        return {"local": True, "file": path.name}
    from .engine import REGISTRY
    lines = ["# CoRelay Assurance Registry (approved standards)", ""]
    for r in REGISTRY:
        lines += [f"## {r['id']} {r['name']} v{r['version']}", f"- Owner: {r['owner']}",
                  f"- Validation: {r['method']}", f"- Severity: {r['severity']}; on failure: {r['on_fail']}", ""]
    reg = "\n".join(lines)
    _pt.kb_upload(filename="assurance_registry.md", content=reg, description="CoRelay approved QA standards",
                  content_type="text/markdown", kind="procedure")
    return _pt.kb_upload(filename=path.name, content=path.read_text(encoding="utf-8"),
                         description="Public claims-handling timeframes (NY Reg 64, CA FCSPR, TX Ch.542, NAIC #902)",
                         content_type="text/markdown", kind="policy")


def kb_search(query):
    if not _pt:
        return []
    try:
        return _pt.kb_search(query, limit=3) or []
    except Exception:
        return []


def kb_ground(text, conversation_id):
    if not _pt:
        return None
    try:
        return _pt.kb_ground(text, conversation_id=conversation_id, agent_id="corelay-sentinel")
    except Exception:
        return None


def flush():
    if _pt:
        _pt.flush(timeout=5)
