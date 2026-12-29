from typing import TypedDict, Optional
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from . import config, db as dbmod
from langgraph.types import interrupt
from .models import IntentResult, ApprovalRequest
from .llm import classify
from . import tools, permissions, guard, memory, router, reflexion, observability, memory_layers
import time as _time

REFUND_APPROVAL_THRESHOLD = config.REFUND_APPROVAL_THRESHOLD

class State(TypedDict, total=False):
    user_input: str
    intent: dict
    tool_result: dict
    reply: str
    approved: Optional[bool]
    idempotency_key: str
    db_path: str
    user_id: str
    user_memory: dict
    trace: list
    trace_id: str
    reflections: list

def node_classify(s: State) -> State:
    # ReAct的Reason步:模型路由(fast档)→结构化输出→幻觉校验→再行动
    _t0 = _time.time()
    decision = router.route("classify", complexity=0.5)
    r = guard.validate_intent(s["user_input"], classify(s["user_input"]))
    cost = router.record(decision, tokens=200)
    if s.get("trace_id"):
        observability.record_span(s["trace_id"], "classify", (_time.time()-_t0)*1000,
                                  200, cost, decision.tier, path=s.get("db_path"))
    mem = memory.recall(s["user_id"], s.get("db_path")) if s.get("user_id") else {}
    return {"intent": r.model_dump(), "user_memory": mem,
            "trace": s.get("trace", []) + [f"classify:{r.intent}"]}

def route(s: State) -> str:
    i = s["intent"]
    if i["intent"] == "other" or not i.get("order_id"):
        return "fallback"
    if i["intent"] == "refund":
        amt = i.get("amount") or tools.order_amount(i["order_id"], s.get("db_path"))
        decision = permissions.check("execute_refund", amt)
        return {"allow": "refund", "approval": "approval", "deny": "rejected"}[decision]
    return i["intent"]  # query_order / logistics

def node_query(s: State) -> State:
    r = tools.query_order(s["intent"]["order_id"], s.get("db_path"))
    reply = (f"订单{r['order_id']}:{r['item']},{r['status']},金额{r['amount']}元"
             if r["ok"] else f"订单{r['order_id']}不存在,请核对订单号")
    return {"tool_result": r, "reply": reply, "trace": s["trace"] + ["tool:query_order"]}

def node_logistics(s: State) -> State:
    r = tools.query_logistics(s["intent"]["order_id"], s.get("db_path"))
    reply = f"订单{r['order_id']}物流:{r['logistics']}" if r["ok"] else "订单不存在,请核对订单号"
    return {"tool_result": r, "reply": reply, "trace": s["trace"] + ["tool:query_logistics"]}

def _refund_amount(s: State) -> float:
    i = s["intent"]
    return i.get("amount") or tools.order_amount(i["order_id"], s.get("db_path"))

def node_approval(s: State) -> State:
    """人工审核:interrupt挂起图执行,checkpoint保存状态,Command(resume=)恢复。"""
    req = ApprovalRequest(order_id=s["intent"]["order_id"], amount=_refund_amount(s))
    decision = interrupt(req.model_dump())
    return {"approved": bool(decision), "trace": s["trace"] + [f"approval:{decision}"]}

def route_after_approval(s: State) -> str:
    return "refund" if s.get("approved") else "rejected"

def node_refund(s: State) -> State:
    if permissions.check("execute_refund", _refund_amount(s),
                         role="admin" if s.get("approved") else "agent") == "deny":
        return {"reply": "退款金额超过系统上限,请联系人工客服",
                "trace": s["trace"] + ["permission:deny"]}
    # Reflexion自检:高风险操作执行前自我批判,超额自动修正为可退额
    chk = reflexion.reflect_and_fix(s["intent"]["order_id"], _refund_amount(s), s.get("db_path"))
    if s.get("trace_id"):
        observability.record_span(s["trace_id"], "reflexion", 0, 120, 0.00024, "small", path=s.get("db_path"))
    if not chk["ok"]:
        return {"reply": "退款自检未通过:" + ";".join(chk["reflections"][-1]["issues"]) + ",已转人工客服",
                "reflections": chk["reflections"], "trace": s["trace"] + ["reflexion:fail"]}
    r = tools.execute_refund(s["intent"]["order_id"], chk["amount"], s.get("idempotency_key"), s.get("db_path"))
    reply = (f"订单{r['order_id']}退款{r['refunded']}元已提交,1-3个工作日到账"
             if r["ok"] else f"退款失败:{r['error']}")
    if r["ok"] and s.get("user_id"):
        memory.remember(s["user_id"], "last_refund_order", r["order_id"], s.get("db_path"))
    if r["ok"] and not guard.check_reply_grounding(reply, r):
        reply = f"订单{r['order_id']}退款已提交,1-3个工作日到账"  # grounding失败→模板兜底
    if s.get("user_id"):
        memory_layers.record_episode(s["user_id"], None, f"退款{s['intent']['order_id']} {chk['amount']}元",
                                     "refund", "completed" if r["ok"] else "failed", s.get("db_path"))
    return {"tool_result": r, "reply": reply, "reflections": chk["reflections"],
            "trace": s["trace"] + ["reflexion:pass", "tool:execute_refund"]}

def node_rejected(s: State) -> State:
    return {"reply": "大额退款审批未通过,如有疑问请联系人工客服",
            "trace": s["trace"] + ["rejected"]}

def node_fallback(s: State) -> State:
    return {"reply": "请提供订单号(格式ORD+数字)并说明需求:查订单/查物流/退款",
            "trace": s["trace"] + ["fallback"]}

def sqlite_checkpointer(path=None):
    """SqliteSaver持久化checkpoint:进程重启后挂起审批可恢复。"""
    import os, sqlite3
    from langgraph.checkpoint.sqlite import SqliteSaver
    path = path or config.CHECKPOINT_PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    saver = SqliteSaver(conn); saver.setup()
    return saver

def build_graph(checkpointer=None, db_path=None, checkpoint_path=None):
    dbmod.init_db(db_path)
    g = StateGraph(State)
    g.add_node("classify", node_classify)
    g.add_node("query_order", node_query)
    g.add_node("logistics", node_logistics)
    g.add_node("approval", node_approval)
    g.add_node("refund", node_refund)
    g.add_node("rejected", node_rejected)
    g.add_node("fallback", node_fallback)
    g.add_edge(START, "classify")
    g.add_conditional_edges("classify", route,
        ["query_order", "logistics", "refund", "approval", "fallback", "rejected"])
    g.add_conditional_edges("approval", route_after_approval, ["refund", "rejected"])
    for n in ["query_order", "logistics", "refund", "rejected", "fallback"]:
        g.add_edge(n, END)
    return g.compile(checkpointer=checkpointer or sqlite_checkpointer(checkpoint_path))

def run(text: str, thread_id: str = "demo", graph=None, db_path=None, idempotency_key=None) -> dict:
    import uuid
    graph = graph or build_graph(db_path=db_path)
    return graph.invoke({"user_input": text, "trace": [], "db_path": db_path,
                         "idempotency_key": idempotency_key or uuid.uuid4().hex},
                        {"configurable": {"thread_id": thread_id}})
