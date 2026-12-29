"""SQLite持久化:订单/退款表,真实CRUD+事务。生产可换Postgres,接口不变。"""
import os, sqlite3, threading
from . import config

_lock = threading.Lock()
SEED = [
    ("ORD1001", "机械键盘", 299.0, "已发货", "杭州转运中心,预计明天送达"),
    ("ORD1002", "显示器", 1299.0, "已签收", "已签收"),
    ("ORD1003", "鼠标垫", 89.0, "待发货", "仓库备货中"),
    ("ORD1004", "笔记本电脑", 5999.0, "已签收", "已签收"),
    ("ORD1005", "耳机", 459.0, "已发货", "上海转运中心"),
]

def connect(path=None):
    path = path or config.DB_PATH
    if path != ":memory:":
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db(path=None):
    with _lock, connect(path) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS orders(
          order_id TEXT PRIMARY KEY, item TEXT NOT NULL,
          amount REAL NOT NULL CHECK(amount>0), status TEXT NOT NULL,
          logistics TEXT NOT NULL DEFAULT '',
          refunded_amount REAL NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE IF NOT EXISTS refunds(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          idempotency_key TEXT NOT NULL UNIQUE,
          order_id TEXT NOT NULL REFERENCES orders(order_id),
          amount REAL NOT NULL CHECK(amount>0),
          status TEXT NOT NULL DEFAULT 'submitted',
          created_at TEXT NOT NULL DEFAULT (datetime('now')));
        """)
        c.executemany("INSERT OR IGNORE INTO orders(order_id,item,amount,status,logistics) VALUES(?,?,?,?,?)", SEED)
    return path or config.DB_PATH

def get_order(order_id, path=None):
    with connect(path) as c:
        r = c.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchone()
    return dict(r) if r else None

def list_orders(path=None):
    with connect(path) as c:
        return [dict(r) for r in c.execute("SELECT * FROM orders ORDER BY order_id")]

def create_refund(order_id, amount, idempotency_key, path=None):
    """事务内:幂等检查→金额校验(累计退款≤订单金额)→落退款单→更新订单。"""
    if amount is None or amount <= 0:
        return {"ok": False, "order_id": order_id, "error": "退款金额必须大于0"}
    with _lock, connect(path) as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            dup = c.execute("SELECT * FROM refunds WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if dup:
                c.execute("COMMIT")
                return {"ok": True, "order_id": order_id, "refunded": dup["amount"],
                        "refund_id": dup["id"], "idempotent_replay": True,
                        "status": "退款已提交,1-3个工作日到账"}
            o = c.execute("SELECT * FROM orders WHERE order_id=?", (order_id,)).fetchone()
            if not o:
                c.execute("ROLLBACK")
                return {"ok": False, "order_id": order_id, "error": "订单不存在"}
            if o["refunded_amount"] + amount > o["amount"] + 1e-9:
                c.execute("ROLLBACK")
                return {"ok": False, "order_id": order_id,
                        "error": f"累计退款超过订单金额(已退{o['refunded_amount']}元,订单{o['amount']}元)"}
            cur = c.execute("INSERT INTO refunds(idempotency_key,order_id,amount) VALUES(?,?,?)",
                            (idempotency_key, order_id, amount))
            new_refunded = o["refunded_amount"] + amount
            status = "已退款" if abs(new_refunded - o["amount"]) < 1e-9 else "部分退款"
            c.execute("UPDATE orders SET refunded_amount=?, status=? WHERE order_id=?",
                      (new_refunded, status, order_id))
            c.execute("COMMIT")
            return {"ok": True, "order_id": order_id, "refunded": amount,
                    "refund_id": cur.lastrowid, "idempotent_replay": False,
                    "status": "退款已提交,1-3个工作日到账"}
        except Exception:
            c.execute("ROLLBACK"); raise
