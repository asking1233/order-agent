"""记忆压缩(面试题8):上下文达窗口90%触发,保留最近3轮,
摘要保留:用户诉求/已完成事项/共识/未解决问题,目标压到原长20-30%。"""
def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 2)  # 粗估:中文约2字/token量级,生产换tiktoken

def should_compress(messages, context_window=8000, threshold=0.9) -> bool:
    total = sum(estimate_tokens(m.get("content", "")) for m in messages)
    return total >= context_window * threshold

def summarize(old: list) -> dict:
    """规则抽取式摘要(无模型可测);生产可换LLM摘要,字段不变。"""
    text = "\n".join(m.get("content", "") for m in old)
    pick = lambda keys: [ln.strip() for ln in text.splitlines()
                         if any(k in ln for k in keys)][:5]
    return {"诉求": pick(["退款", "查", "要", "帮我"]),
            "已完成": pick(["已提交", "已退款", "已发货", "完成"]),
            "共识": pick(["确认", "同意", "好的", "可以"]),
            "未解决": pick(["审批", "待", "未", "问题"])}

def compress(messages, keep_rounds=3, context_window=8000):
    """返回(新messages, 是否压缩)。最近keep_rounds轮原文保留,其余变一条摘要。"""
    if not should_compress(messages, context_window):
        return messages, False
    keep = keep_rounds * 2  # 一轮=user+assistant
    old, recent = messages[:-keep], messages[-keep:]
    s = summarize(old)
    summary = {"role": "system", "content": "【历史摘要】" + "; ".join(
        f"{k}:{'/'.join(v) if v else '无'}" for k, v in s.items())}
    return [summary] + recent, True
