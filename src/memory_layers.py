"""记忆四层(2026架构):
working=会话图状态checkpoint(SqliteSaver,src/agent.py)
episodic=历史会话摘要表(跨会话事件,本模块)
semantic=用户偏好/画像(user_memory表,src/memory.py的remember/recall)
procedural=技能/规则文件(skills/*.md,本模块加载,改文件即改行为无需改代码)"""
import glob, json, os
from . import db, memory

SKILLS_DIR = os.getenv("SKILLS_DIR", "skills")

def _ensure(path=None):
    with db.connect(path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS episodic_memory(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, thread_id TEXT,
            summary TEXT NOT NULL, intent TEXT, outcome TEXT,
            created_at TEXT DEFAULT (datetime('now')))""")

def record_episode(user_id, thread_id, summary, intent=None, outcome=None, path=None):
    _ensure(path)
    with db.connect(path) as c:
        c.execute("INSERT INTO episodic_memory(user_id,thread_id,summary,intent,outcome) VALUES(?,?,?,?,?)",
                  (user_id, thread_id, summary, intent, outcome))

def recall_episodes(user_id, limit=5, path=None) -> list:
    _ensure(path)
    with db.connect(path) as c:
        rows = c.execute("SELECT summary,intent,outcome,created_at FROM episodic_memory "
                         "WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()
    return [dict(r) for r in rows]

def load_procedural(skills_dir=None) -> dict:
    """加载技能规则文件:{技能名: 规则文本}。注入Context Engineering的procedural层。"""
    d = skills_dir or SKILLS_DIR
    out = {}
    for f in sorted(glob.glob(os.path.join(d, "*.md"))):
        out[os.path.splitext(os.path.basename(f))[0]] = open(f, encoding="utf-8").read()
    return out

def build_context(user_id=None, thread_id=None, path=None) -> dict:
    """Context Engineering:组装四层记忆为结构化上下文(替代堆Prompt)。"""
    return {
        "working": {"thread_id": thread_id},
        "episodic": recall_episodes(user_id, path=path) if user_id else [],
        "semantic": memory.recall(user_id, path) if user_id else {},
        "procedural": load_procedural(),
    }
