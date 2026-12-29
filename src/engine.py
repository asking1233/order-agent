"""Agent引擎(面试题1/2/6/7):while循环+预算/迭代双上限+工具注册表
+动态注册+多tool并行双重超时+name路由+未知工具兜底自纠。
与LangGraph版(src/agent.py)互补:这里是手写引擎,展示框架底层原理。"""
import json, time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from . import permissions
from .compression import estimate_tokens

class ToolRegistry:
    """工具注册表:动态注册/注销,导出OpenAI/MCP兼容的工具定义。"""
    def __init__(self): self._tools = {}
    def register(self, name, fn, description="", parameters=None):
        self._tools[name] = {"fn": fn, "description": description,
                             "parameters": parameters or {"type": "object", "properties": {}}}
    def unregister(self, name): self._tools.pop(name, None)
    def get(self, name): return self._tools.get(name)
    def definitions(self):
        return [{"type": "function", "function": {"name": n, "description": t["description"],
                 "parameters": t["parameters"]}} for n, t in self._tools.items()]
    def mcp_definitions(self):
        return [{"name": n, "description": t["description"], "inputSchema": t["parameters"]}
                for n, t in self._tools.items()]

class AgentEngine:
    def __init__(self, llm_call, registry: ToolRegistry, max_iterations=10,
                 token_budget=8000, budget_ratio=0.8,
                 tool_timeout=5.0, total_timeout=15.0):
        self.llm_call, self.registry = llm_call, registry
        self.max_iterations, self.token_budget = max_iterations, token_budget
        self.budget_ratio = budget_ratio
        self.tool_timeout, self.total_timeout = tool_timeout, total_timeout

    def _exec_one(self, call):
        name, args = call.get("name", ""), call.get("arguments") or {}
        tool = self.registry.get(name)
        if tool is None:  # 幻觉工具名:返回错误让模型下一轮自纠,不崩溃
            return {"tool": name, "ok": False,
                    "error": f"unknown tool '{name}', available: {list(self.registry._tools)}"}
        if name in permissions.TOOL_LEVELS and permissions.check(name, float(args.get("amount", 0) or 0)) == "deny":
            return {"tool": name, "ok": False, "error": "permission denied"}
        try:
            return {"tool": name, "ok": True, "result": tool["fn"](**args)}
        except Exception as e:
            return {"tool": name, "ok": False, "error": f"{type(e).__name__}: {e}"}

    def _exec_parallel(self, calls):
        """多tool并行+双重超时:单工具timeout与整批total_timeout。"""
        deadline = time.time() + self.total_timeout
        with ThreadPoolExecutor(max_workers=max(1, len(calls))) as ex:
            futs = [ex.submit(self._exec_one, c) for c in calls]
            out = []
            for c, f in zip(calls, futs):
                wait = max(0.01, min(self.tool_timeout, deadline - time.time()))
                try: out.append(f.result(timeout=wait))
                except FutTimeout:
                    out.append({"tool": c.get("name"), "ok": False, "error": "tool timeout"})
            return out

    def run(self, messages):
        """while循环:预算检查(token达上限80%停)→LLM→tool_calls?执行回填:结束。
        迭代上限防死循环,超限返回兜底回复。"""
        used = sum(estimate_tokens(m.get("content", "")) for m in messages)
        for i in range(self.max_iterations):
            if used >= self.token_budget * self.budget_ratio:
                return {"reply": "上下文预算已达上限,请开启新会话", "iterations": i,
                        "stop": "budget", "messages": messages}
            resp = self.llm_call(messages, self.registry.definitions())
            used += estimate_tokens(resp.get("content", ""))
            calls = resp.get("tool_calls") or []
            if not calls:
                return {"reply": resp.get("content", ""), "iterations": i + 1,
                        "stop": "done", "messages": messages}
            results = self._exec_parallel(calls)
            for c, r in zip(calls, results):
                messages.append({"role": "tool", "name": c.get("name"),
                                 "content": json.dumps(r, ensure_ascii=False)})
                used += estimate_tokens(messages[-1]["content"])
        return {"reply": "已达最大迭代次数,转人工客服", "iterations": self.max_iterations,
                "stop": "max_iterations", "messages": messages}
