import os, re
from .models import IntentResult

def classify(text: str) -> IntentResult:
    """无key用规则Mock保证可运行可测;有OPENAI_API_KEY且装了langchain-openai则走真实模型结构化输出。"""
    if os.getenv("OPENAI_API_KEY"):
        try:
            from langchain_openai import ChatOpenAI
            llm = ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
            return llm.with_structured_output(IntentResult).invoke(
                f"解析用户意图,订单号格式ORD+数字:\n{text}")
        except ImportError:
            pass
    m = re.search(r"ORD\d+", text, re.I)
    order_id = m.group(0).upper() if m else None
    amt = re.search(r"(\d+(?:\.\d+)?)\s*元", text)
    amount = float(amt.group(1)) if amt else None
    if any(k in text for k in ["退款", "退钱", "退货"]):
        intent = "refund"
    elif any(k in text for k in ["物流", "快递", "到哪", "发货"]):
        intent = "logistics"
    elif any(k in text for k in ["订单", "查", "状态", "买了"]):
        intent = "query_order"
    else:
        intent = "other"
    return IntentResult(intent=intent, order_id=order_id, amount=amount,
                        confidence=0.95 if intent != "other" else 0.4)
