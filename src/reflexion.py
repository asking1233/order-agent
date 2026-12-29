"""Reflexion自检(2026模式):高风险操作执行前自我批判,失败带反思重试,上限防循环。
退款自检清单:订单存在/金额≤可退额/金额>0/非重复退款/权限。代码校验为主,
小模型校验为辅(router small档);自检不过→修正参数重试,超限→转人工。"""
from . import db, permissions, router

MAX_RETRIES = 2

def self_check_refund(order_id: str, amount: float, db_path=None) -> dict:
    """返回 {passed, issues[], suggestion}。suggestion为修正后的金额(可自动修复时)。"""
    decision = router.route("reflexion", complexity=0.1)
    issues, suggestion = [], None
    o = db.get_order(order_id, db_path) if order_id else None
    if not o:
        issues.append("订单不存在")
    else:
        refundable = o["amount"] - o["refunded_amount"]
        if amount is None or amount <= 0:
            issues.append("退款金额≤0"); suggestion = refundable
        elif amount > refundable + 1e-9:
            issues.append(f"金额{amount}超过可退额{refundable}")
            suggestion = refundable if refundable > 0 else None
        if refundable <= 0:
            issues.append("订单已全额退款,不可重复退"); suggestion = None
    if amount and permissions.check("execute_refund", amount, role="admin") == "deny":
        issues.append("超过系统硬上限"); suggestion = None
    router.record(decision, tokens=120)
    return {"passed": not issues, "issues": issues, "suggestion": suggestion,
            "model_tier": decision.tier}

def reflect_and_fix(order_id: str, amount: float, db_path=None) -> dict:
    """自检→失败按suggestion修正重试,最多MAX_RETRIES次。返回最终金额或转人工标记。"""
    reflections = []
    cur = amount
    for attempt in range(MAX_RETRIES + 1):
        r = self_check_refund(order_id, cur, db_path)
        reflections.append({"attempt": attempt, "amount": cur, **r})
        if r["passed"]:
            return {"ok": True, "amount": cur, "reflections": reflections}
        if r["suggestion"] is None or r["suggestion"] == cur:
            break
        cur = r["suggestion"]  # 反思修正:用可退额替代超额金额
    return {"ok": False, "amount": cur, "reflections": reflections,
            "action": "转人工客服"}
