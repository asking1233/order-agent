from typing import Literal, Optional
from pydantic import BaseModel, Field

class IntentResult(BaseModel):
    """LLM结构化输出:概率接口收敛为确定类型,校验失败可重试/兜底。"""
    intent: Literal["query_order", "refund", "logistics", "other"]
    order_id: Optional[str] = Field(default=None, pattern=r"^ORD\d+$")
    amount: Optional[float] = Field(default=None, ge=0)
    confidence: float = Field(ge=0, le=1)

class ApprovalRequest(BaseModel):
    order_id: str
    amount: float
    reason: str = "大额退款需人工审批"
