"""System Prompt分层动态拼装(面试题4)。
7层:①角色②能力边界③工具使用规范④业务规则⑤输出格式⑥租户定制⑦用户偏好/会话上下文
三级覆盖:system默认 < tenant租户 < session会话,同层key后者覆盖前者。"""
LAYERS = ["role", "boundary", "tool_rules", "business_rules", "output_format", "tenant", "session"]
DEFAULTS = {
    "role": "你是订单客服Agent,负责查订单/查物流/退款。",
    "boundary": "不处理订单外问题;不承诺退款到账时间以外的事项;金额以工具结果为准。",
    "tool_rules": "需要数据必须调工具,禁止编造订单号/金额;工具报错时根据错误自纠或追问用户。",
    "business_rules": "退款>500元需人工审批;>10000元拒绝;累计退款不得超过订单金额。",
    "output_format": "简洁中文回复,金额带单位,不输出内部推理。",
    "tenant": "", "session": "",
}
def assemble(tenant: dict = None, session: dict = None, overrides: dict = None) -> str:
    merged = dict(DEFAULTS)
    for src in (overrides or {}, tenant or {}, session or {}):  # 三级覆盖
        for k, v in src.items():
            if k in merged and v: merged[k] = v
    return "\n".join(f"[{k}] {merged[k]}" for k in LAYERS if merged[k])
