"""记忆分层(面试考点:记忆与状态管理)。
短期:thread checkpoint(图状态,SqliteSaver)——会话内多轮/审批挂起。
长期:user_memory表——跨会话用户画像/偏好,落SQLite。
语义记忆(向量检索历史对话)为扩展项,见README。"""
import json
from . import db

def _ensure(path=None):
    with db.connect(path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS user_memory(
            user_id TEXT, key TEXT, value TEXT,
            updated_at TEXT DEFAULT (datetime('now')),
            PRIMARY KEY(user_id,key))""")

def remember(user_id, key, value, path=None):
    _ensure(path)
    with db.connect(path) as c:
        c.execute("INSERT INTO user_memory(user_id,key,value) VALUES(?,?,?) "
                  "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value,updated_at=datetime('now')",
                  (user_id, key, json.dumps(value, ensure_ascii=False)))

def recall(user_id, path=None) -> dict:
    _ensure(path)
    with db.connect(path) as c:
        rows = c.execute("SELECT key,value FROM user_memory WHERE user_id=?", (user_id,)).fetchall()
    return {r["key"]: json.loads(r["value"]) for r in rows}
