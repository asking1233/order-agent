"""幻觉控制(面试考点):模型输出与原文/工具结果交叉校验,不一致就兜底。"""
import re
from .models import IntentResult

CONFIDENCE_FLOOR = 0.6

def validate_intent(text: str, r: IntentResult) -> IntentResult:
    """1)订单号必须在原文出现(防编造);2)金额必须在原文出现;
       3)低置信度降级为other走追问,不硬执行。"""
    if r.order_id and r.order_id not in text.upper():
        return IntentResult(intent="other", confidence=0.0)
    if r.amount is not None:
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
        if not any(abs(n - r.amount) < 1e-9 for n in nums):
            r = r.model_copy(update={"amount": None})  # 金额存疑→按订单可退额走审批链
    if r.confidence < CONFIDENCE_FLOOR and r.intent != "other":
        return IntentResult(intent="other", order_id=r.order_id, confidence=r.confidence)
    return r

def check_reply_grounding(reply: str, tool_result: dict) -> bool:
    """回复中的金额数字必须能在工具结果中找到依据(防回复层幻觉)。"""
    if not tool_result: return True
    allowed = {str(v) for v in tool_result.values() if isinstance(v, (int, float))}
    allowed |= {str(float(v)) for v in tool_result.values() if isinstance(v, (int, float))}
    for n in re.findall(r"\d+(?:\.\d+)?(?=元)", reply):
        if n not in allowed and str(float(n)) not in allowed:
            return False
    return True
