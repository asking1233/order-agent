"""A2A协议(横向Agent协作):agent-card发现 + Task状态机。
状态机8状态:submitted/working/input_required/auth_required/completed/canceled/failed/rejected
合法迁移表强制校验,非法迁移抛错。Task落SQLite,跨进程可查。"""
import json, uuid
from . import db

STATES = ["submitted", "working", "input_required", "auth_required",
          "completed", "canceled", "failed", "rejected"]
TRANSITIONS = {
    "submitted": {"working", "rejected", "canceled", "failed"},
    "working": {"input_required", "auth_required", "completed", "canceled", "failed"},
    "input_required": {"working", "canceled", "failed"},
    "auth_required": {"working", "canceled", "failed"},
    "completed": set(), "canceled": set(), "failed": set(), "rejected": set(),
}
TERMINAL = {"completed", "canceled", "failed", "rejected"}

def agent_card(base_url="http://localhost:8000") -> dict:
    return {
        "protocolVersion": "1.0", "name": "Order Agent",
        "description": "电商订单处理Agent:查订单/查物流/退款,大额退款人工审批",
        "url": base_url, "version": "2.0.0",
        "capabilities": {"streaming": False, "pushNotifications": False, "stateTransitionHistory": True},
        "defaultInputModes": ["text/plain"], "defaultOutputModes": ["text/plain", "application/json"],
        "skills": [
            {"id": "query_order", "name": "查订单", "description": "按订单号查询订单状态与金额",
             "tags": ["order"], "examples": ["查订单ORD1001"]},
            {"id": "query_logistics", "name": "查物流", "description": "查询订单物流进度",
             "tags": ["logistics"], "examples": ["ORD1001物流到哪了"]},
            {"id": "execute_refund", "name": "退款", "description": "执行退款,大额需人工审批(input_required)",
             "tags": ["refund"], "examples": ["订单ORD1002退款1299元"]},
        ],
        "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
    }

def _ensure(path=None):
    with db.connect(path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS a2a_tasks(
            id TEXT PRIMARY KEY, state TEXT NOT NULL, message TEXT,
            result TEXT, history TEXT NOT NULL DEFAULT '[]',
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')))""")

def create_task(message: str, path=None) -> dict:
    _ensure(path)
    tid = uuid.uuid4().hex
    hist = [{"state": "submitted"}]
    with db.connect(path) as c:
        c.execute("INSERT INTO a2a_tasks(id,state,message,history) VALUES(?,?,?,?)",
                  (tid, "submitted", message, json.dumps(hist)))
    return get_task(tid, path)

def transition(task_id: str, new_state: str, result=None, path=None) -> dict:
    _ensure(path)
    t = get_task(task_id, path)
    if t is None: raise KeyError(f"task {task_id} not found")
    if new_state not in TRANSITIONS[t["state"]]:
        raise ValueError(f"非法状态迁移 {t['state']} -> {new_state}")
    hist = t["history"] + [{"state": new_state}]
    with db.connect(path) as c:
        c.execute("UPDATE a2a_tasks SET state=?, result=COALESCE(?,result), history=?, "
                  "updated_at=datetime('now') WHERE id=?",
                  (new_state, json.dumps(result, ensure_ascii=False) if result is not None else None,
                   json.dumps(hist), task_id))
    return get_task(task_id, path)

def get_task(task_id: str, path=None):
    _ensure(path)
    with db.connect(path) as c:
        r = c.execute("SELECT * FROM a2a_tasks WHERE id=?", (task_id,)).fetchone()
    if not r: return None
    d = dict(r)
    d["history"] = json.loads(d["history"])
    d["result"] = json.loads(d["result"]) if d["result"] else None
    return d
