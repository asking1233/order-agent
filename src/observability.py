"""可观测性:trace_id全链路+每步span(token/耗时/成本)落SQLite,/metrics聚合。
对标LangSmith/OpenTelemetry语义:trace>span,parent关系用step序号表达。"""
import threading, time, uuid
from contextlib import contextmanager
from . import db

_lock = threading.Lock()

def _ensure(path=None):
    with db.connect(path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS spans(
            id INTEGER PRIMARY KEY AUTOINCREMENT, trace_id TEXT NOT NULL,
            step TEXT NOT NULL, duration_ms REAL, tokens INTEGER DEFAULT 0,
            cost_cny REAL DEFAULT 0, model_tier TEXT, status TEXT DEFAULT 'ok',
            created_at TEXT DEFAULT (datetime('now')))""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id)")

def new_trace_id() -> str:
    return uuid.uuid4().hex

def record_span(trace_id, step, duration_ms=0.0, tokens=0, cost_cny=0.0,
                model_tier=None, status="ok", path=None):
    _ensure(path)
    with _lock, db.connect(path) as c:
        c.execute("INSERT INTO spans(trace_id,step,duration_ms,tokens,cost_cny,model_tier,status) "
                  "VALUES(?,?,?,?,?,?,?)",
                  (trace_id, step, round(duration_ms, 2), tokens, round(cost_cny, 6), model_tier, status))

@contextmanager
def span(trace_id, step, tokens=0, cost_cny=0.0, model_tier=None, path=None):
    t0 = time.time(); status = "ok"
    try:
        yield
    except Exception:
        status = "error"; raise
    finally:
        record_span(trace_id, step, (time.time() - t0) * 1000, tokens, cost_cny, model_tier, status, path)

def trace_spans(trace_id, path=None) -> list:
    _ensure(path)
    with db.connect(path) as c:
        return [dict(r) for r in c.execute(
            "SELECT step,duration_ms,tokens,cost_cny,model_tier,status,created_at "
            "FROM spans WHERE trace_id=? ORDER BY id", (trace_id,))]

def metrics(path=None) -> dict:
    _ensure(path)
    with db.connect(path) as c:
        agg = c.execute("SELECT COUNT(DISTINCT trace_id) traces, COUNT(*) spans, "
                        "COALESCE(SUM(tokens),0) tokens, COALESCE(SUM(cost_cny),0) cost, "
                        "COALESCE(AVG(duration_ms),0) avg_ms FROM spans").fetchone()
        by_step = [dict(r) for r in c.execute(
            "SELECT step, COUNT(*) calls, ROUND(AVG(duration_ms),2) avg_ms, "
            "SUM(tokens) tokens, ROUND(SUM(cost_cny),6) cost_cny FROM spans GROUP BY step ORDER BY calls DESC")]
        by_tier = [dict(r) for r in c.execute(
            "SELECT model_tier, COUNT(*) calls, SUM(tokens) tokens, ROUND(SUM(cost_cny),6) cost_cny "
            "FROM spans WHERE model_tier IS NOT NULL GROUP BY model_tier")]
    return {"traces": agg["traces"], "spans": agg["spans"], "total_tokens": agg["tokens"],
            "total_cost_cny": round(agg["cost"], 6), "avg_span_ms": round(agg["avg_ms"], 2),
            "by_step": by_step, "by_model_tier": by_tier}
