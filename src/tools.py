"""工具层:走SQLite事务。换订单/支付微服务时接口不变。"""
import uuid
from . import db

def query_order(order_id: str, db_path=None) -> dict:
    o = db.get_order(order_id, db_path)
    if not o: return {"ok": False, "order_id": order_id, "error": "订单不存在"}
    return {"ok": True, **o}

def query_logistics(order_id: str, db_path=None) -> dict:
    o = db.get_order(order_id, db_path)
    if not o: return {"ok": False, "order_id": order_id, "error": "订单不存在"}
    return {"ok": True, "order_id": order_id, "logistics": o["logistics"]}

def order_amount(order_id: str, db_path=None) -> float:
    o = db.get_order(order_id, db_path)
    return o["amount"] - o["refunded_amount"] if o else 0.0

def execute_refund(order_id: str, amount: float, idempotency_key: str = None, db_path=None) -> dict:
    return db.create_refund(order_id, amount, idempotency_key or uuid.uuid4().hex, db_path)
