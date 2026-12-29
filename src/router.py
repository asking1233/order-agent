"""异构模型路由(2026架构:规划强模型/执行快模型/校验小模型)。
按任务类型+复杂度选档位,记录每档调用量与估算成本。
无key时mock执行,但路由决策与成本统计真实运行;有key时按档位映射真实模型名。"""
import os, threading
from dataclasses import dataclass

# 档位: (模型名env覆盖, 单价 元/1k token 输入+输出合并估算)
TIERS = {
    "strong": (os.getenv("MODEL_STRONG", "gpt-4o"), 0.10),        # 规划/复杂推理
    "fast":   (os.getenv("MODEL_FAST", "gpt-4o-mini"), 0.005),    # 执行/意图分类
    "small":  (os.getenv("MODEL_SMALL", "gpt-4o-mini"), 0.002),   # 校验/自检
}
TASK_TIER = {"plan": "strong", "complex_reasoning": "strong",
             "classify": "fast", "execute": "fast", "summarize": "fast",
             "verify": "small", "reflexion": "small", "guard": "small"}

@dataclass
class RouteDecision:
    task: str; tier: str; model: str; reason: str

_stats = {t: {"calls": 0, "tokens": 0, "cost_cny": 0.0} for t in TIERS}
_lock = threading.Lock()

def route(task: str, complexity: float = 0.0) -> RouteDecision:
    """复杂度>0.8升级strong;<0.2降small。complexity由置信度/金额/多步数估算。"""
    tier = TASK_TIER.get(task, "fast")
    reason = f"task={task}默认{tier}"
    if complexity > 0.8 and tier != "strong":
        tier, reason = "strong", f"复杂度{complexity:.2f}>0.8升级strong"
    elif complexity < 0.2 and tier == "fast":
        tier, reason = "small", f"复杂度{complexity:.2f}<0.2降small省成本"
    return RouteDecision(task, tier, TIERS[tier][0], reason)

def record(decision: RouteDecision, tokens: int) -> float:
    cost = tokens / 1000 * TIERS[decision.tier][1]
    with _lock:
        s = _stats[decision.tier]
        s["calls"] += 1; s["tokens"] += tokens; s["cost_cny"] = round(s["cost_cny"] + cost, 6)
    return cost

def stats() -> dict:
    with _lock:
        total = sum(s["cost_cny"] for s in _stats.values())
        # 对照基线:全部走strong的成本
        baseline = sum(s["tokens"] / 1000 * TIERS["strong"][1] for s in _stats.values())
        return {"tiers": {k: dict(v) for k, v in _stats.items()},
                "total_cost_cny": round(total, 6),
                "all_strong_baseline_cny": round(baseline, 6),
                "saved_ratio": round(1 - total / baseline, 4) if baseline else 0.0}
