"""多模型抽象层+SSE流式解析(面试题1/3/5)。
OpenAI兼容协议:换base_url/model即可接DeepSeek/Qwen/GLM等国产模型。
SSE分片组装:tool_calls按index拼arguments碎片;reasoning与content分离。"""
import json, os

class LLMConfig:
    def __init__(self, model=None, base_url=None, api_key=None):
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.base_url = base_url or os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")

def parse_sse(lines):
    """输入SSE行迭代器,输出{content, reasoning, tool_calls, finish_reason, usage}。
    tool_calls分片:同一index的function.arguments逐段拼接。"""
    content, reasoning, calls, finish, usage = "", "", {}, None, None
    for line in lines:
        line = line.strip()
        if not line.startswith("data:"): continue
        data = line[5:].strip()
        if data == "[DONE]": break
        chunk = json.loads(data)
        if chunk.get("usage"): usage = chunk["usage"]
        for choice in chunk.get("choices", []):
            delta = choice.get("delta", {})
            content += delta.get("content") or ""
            reasoning += delta.get("reasoning_content") or delta.get("reasoning") or ""
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", 0),
                                        {"id": "", "name": "", "arguments": ""})
                if tc.get("id"): slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"): slot["name"] += fn["name"]
                if fn.get("arguments"): slot["arguments"] += fn["arguments"]
            if choice.get("finish_reason"): finish = choice["finish_reason"]
    tool_calls = []
    for i in sorted(calls):
        c = calls[i]
        try: args = json.loads(c["arguments"]) if c["arguments"] else {}
        except json.JSONDecodeError: args = {"_raw": c["arguments"]}
        tool_calls.append({"id": c["id"], "name": c["name"], "arguments": args})
    return {"content": content, "reasoning": reasoning, "tool_calls": tool_calls,
            "finish_reason": finish, "usage": usage}

class OpenAICompatClient:
    """真实调用(httpx流式);无key时抛错,由上层降级Mock。"""
    def __init__(self, config=None): self.cfg = config or LLMConfig()
    def chat_stream(self, messages, tools=None):
        import httpx
        if not self.cfg.api_key: raise RuntimeError("no API key")
        body = {"model": self.cfg.model, "messages": messages, "stream": True,
                "stream_options": {"include_usage": True}}
        if tools: body["tools"] = tools  # 每轮都发工具定义(面试题6)
        with httpx.stream("POST", f"{self.cfg.base_url}/chat/completions", json=body,
                          headers={"Authorization": f"Bearer {self.cfg.api_key}"},
                          timeout=60) as r:
            r.raise_for_status()
            return parse_sse(r.iter_lines())
