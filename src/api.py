"""FastAPI服务:/chat 会话、interrupt审批、健康检查。"""
import time, uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from langgraph.types import Command
from pydantic import BaseModel, Field
from . import config, db
from .agent import build_graph
from .logging_setup import setup_logging

log = setup_logging(config.LOG_LEVEL)
state = {}

@asynccontextmanager
async def lifespan(app):
    db.init_db()
    state["graph"] = build_graph()
    log.info("service started")
    yield

app = FastAPI(title="Order Agent", version="1.0.0", lifespan=lifespan)

@app.middleware("http")
async def log_mw(request: Request, call_next):
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    t0 = time.time()
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"request_id": rid, "path": request.url.path})
        return JSONResponse(status_code=500, content={"error": "internal_error", "request_id": rid})
    log.info("request", extra={"request_id": rid, "path": request.url.path,
             "status": resp.status_code, "duration_ms": round((time.time()-t0)*1000, 1)})
    resp.headers["x-request-id"] = rid
    return resp

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default_factory=lambda: uuid.uuid4().hex)

def _result(out, thread_id):
    if "__interrupt__" in out and out["__interrupt__"]:
        return {"thread_id": thread_id, "status": "pending_approval",
                "approval": out["__interrupt__"][0].value, "reply": None}
    return {"thread_id": thread_id, "status": "completed",
            "reply": out.get("reply"), "intent": out.get("intent"),
            "tool_result": out.get("tool_result"), "trace": out.get("trace"),
            "trace_id": out.get("trace_id"), "reflections": out.get("reflections")}

@app.get("/health")
def health():
    return {"status": "ok", "orders": len(db.list_orders())}

@app.post("/chat")
def chat(body: ChatIn, idempotency_key: str = Header(default=None)):
    cfg = {"configurable": {"thread_id": body.thread_id}}
    from . import observability as _obs
    trace_id = _obs.new_trace_id()
    out = state["graph"].invoke(
        {"user_input": body.message, "trace": [], "trace_id": trace_id,
         "idempotency_key": idempotency_key or uuid.uuid4().hex}, cfg)
    out = {**out, "trace_id": trace_id}
    log.info("chat", extra={"thread_id": body.thread_id})
    return _result(out, body.thread_id)

@app.post("/threads/{thread_id}/approve")
def approve(thread_id: str):
    return _resume(thread_id, True)

@app.post("/threads/{thread_id}/reject")
def reject(thread_id: str):
    return _resume(thread_id, False)

def _resume(thread_id, decision):
    cfg = {"configurable": {"thread_id": thread_id}}
    snap = state["graph"].get_state(cfg)
    if not snap.next:
        raise HTTPException(409, "no pending approval for this thread")
    out = state["graph"].invoke(Command(resume=decision), cfg)
    return _result(out, thread_id)

@app.get("/threads/{thread_id}")
def thread_state(thread_id: str):
    snap = state["graph"].get_state({"configurable": {"thread_id": thread_id}})
    if not snap.values:
        raise HTTPException(404, "thread not found")
    return {"thread_id": thread_id, "pending": list(snap.next),
            "values": {k: v for k, v in snap.values.items() if k != "db_path"}}

@app.get("/orders/{order_id}")
def get_order(order_id: str):
    o = db.get_order(order_id)
    if not o: raise HTTPException(404, "order not found")
    return o

@app.get("/orders")
def list_orders():
    return db.list_orders()

# ---- 2026架构:A2A横向协作 + 可观测性 ----
from . import a2a, observability, router as model_router

@app.get("/.well-known/agent-card.json")
def get_agent_card(request: Request):
    return a2a.agent_card(str(request.base_url).rstrip("/"))

class A2ATaskIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    user_id: str = "a2a-client"

@app.post("/a2a/tasks")
def create_a2a_task(body: A2ATaskIn):
    """A2A任务:submitted→working→(input_required等审批|completed/failed)"""
    task = a2a.create_task(body.message)
    a2a.transition(task["id"], "working")
    trace_id = observability.new_trace_id()
    try:
        out = state["graph"].invoke(
            {"user_input": body.message, "trace": [], "trace_id": trace_id,
             "user_id": body.user_id, "idempotency_key": task["id"]},
            {"configurable": {"thread_id": f"a2a-{task['id']}"}})
    except Exception as e:
        a2a.transition(task["id"], "failed", {"error": str(e)})
        raise
    if out.get("__interrupt__"):
        t = a2a.transition(task["id"], "input_required",
                           {"approval": out["__interrupt__"][0].value, "trace_id": trace_id})
    else:
        t = a2a.transition(task["id"], "completed",
                           {"reply": out.get("reply"), "intent": out.get("intent"), "trace_id": trace_id})
    return t

@app.get("/a2a/tasks/{task_id}")
def get_a2a_task(task_id: str):
    t = a2a.get_task(task_id)
    if not t: raise HTTPException(404, "task not found")
    return t

@app.post("/a2a/tasks/{task_id}/approve")
def approve_a2a_task(task_id: str):
    return _a2a_resume(task_id, True)

@app.post("/a2a/tasks/{task_id}/reject")
def reject_a2a_task(task_id: str):
    return _a2a_resume(task_id, False)

def _a2a_resume(task_id, decision):
    t = a2a.get_task(task_id)
    if not t: raise HTTPException(404, "task not found")
    if t["state"] != "input_required":
        raise HTTPException(409, f"task state is {t['state']}, not input_required")
    a2a.transition(task_id, "working")
    out = state["graph"].invoke(Command(resume=decision),
                                {"configurable": {"thread_id": f"a2a-{task_id}"}})
    return a2a.transition(task_id, "completed", {"reply": out.get("reply")})

@app.post("/a2a/tasks/{task_id}/cancel")
def cancel_a2a_task(task_id: str):
    try:
        return a2a.transition(task_id, "canceled")
    except KeyError:
        raise HTTPException(404, "task not found")
    except ValueError as e:
        raise HTTPException(409, str(e))

@app.get("/metrics")
def get_metrics():
    m = observability.metrics()
    m["model_routing"] = model_router.stats()
    return m

@app.get("/traces/{trace_id}")
def get_trace(trace_id: str):
    spans = observability.trace_spans(trace_id)
    if not spans: raise HTTPException(404, "trace not found")
    return {"trace_id": trace_id, "spans": spans}
