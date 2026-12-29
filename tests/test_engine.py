import json, time, unittest
from src.engine import AgentEngine, ToolRegistry
from src.prompt import assemble
from src.llm_client import parse_sse
from src.compression import compress, should_compress

def reg():
    r = ToolRegistry()
    r.register("query_order", lambda order_id: {"status": "已发货"}, "查订单",
               {"type": "object", "properties": {"order_id": {"type": "string"}}})
    return r

class TestEngine(unittest.TestCase):
    def test_tool_loop_then_reply(self):
        seq = [{"content": "", "tool_calls": [{"name": "query_order", "arguments": {"order_id": "ORD1001"}}]},
               {"content": "已发货", "tool_calls": []}]
        e = AgentEngine(lambda m, t: seq.pop(0), reg())
        out = e.run([{"role": "user", "content": "查ORD1001"}])
        self.assertEqual(out["reply"], "已发货"); self.assertEqual(out["iterations"], 2)
    def test_unknown_tool_self_correct(self):
        seq = [{"content": "", "tool_calls": [{"name": "fly_to_moon", "arguments": {}}]},
               {"content": "抱歉,换个方式", "tool_calls": []}]
        e = AgentEngine(lambda m, t: seq.pop(0), reg())
        out = e.run([{"role": "user", "content": "x"}])
        self.assertIn("unknown tool", out["messages"][-1]["content"])
        self.assertEqual(out["stop"], "done")
    def test_max_iterations_guard(self):
        e = AgentEngine(lambda m, t: {"content": "", "tool_calls":
                        [{"name": "query_order", "arguments": {"order_id": "O"}}]},
                        reg(), max_iterations=3)
        out = e.run([{"role": "user", "content": "x"}])
        self.assertEqual(out["stop"], "max_iterations")
    def test_budget_guard(self):
        e = AgentEngine(lambda m, t: {"content": "ok", "tool_calls": []}, reg(), token_budget=10)
        out = e.run([{"role": "user", "content": "长" * 100}])
        self.assertEqual(out["stop"], "budget")
    def test_parallel_and_timeout(self):
        r = reg(); r.register("slow", lambda: time.sleep(2), "慢工具")
        seq = [{"content": "", "tool_calls": [{"name": "query_order", "arguments": {"order_id": "O"}},
                                              {"name": "slow", "arguments": {}}]},
               {"content": "done", "tool_calls": []}]
        e = AgentEngine(lambda m, t: seq.pop(0), r, tool_timeout=0.2, total_timeout=1)
        out = e.run([{"role": "user", "content": "x"}])
        contents = [m["content"] for m in out["messages"] if m["role"] == "tool"]
        self.assertTrue(any("tool timeout" in c for c in contents))
    def test_dynamic_register(self):
        r = reg(); self.assertEqual(len(r.definitions()), 1)
        r.register("new_tool", lambda: 1, "新"); self.assertEqual(len(r.mcp_definitions()), 2)
        r.unregister("new_tool"); self.assertEqual(len(r.definitions()), 1)

class TestPromptSSECompression(unittest.TestCase):
    def test_prompt_layers_override(self):
        s = assemble(tenant={"business_rules": "租户规则:退款>100审批"},
                     session={"session": "用户偏好微信退款"})
        self.assertIn("租户规则", s); self.assertIn("微信退款", s); self.assertIn("[role]", s)
    def test_sse_tool_call_fragments(self):
        lines = [
            'data: {"choices":[{"delta":{"reasoning_content":"想一下","content":""}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"query_","arguments":"{\\"order"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"order","arguments":"_id\\":\\"ORD1001\\"}"}}]},"finish_reason":"tool_calls"}]}',
            'data: [DONE]']
        r = parse_sse(lines)
        self.assertEqual(r["reasoning"], "想一下")
        self.assertEqual(r["tool_calls"][0]["name"], "query_order")
        self.assertEqual(r["tool_calls"][0]["arguments"], {"order_id": "ORD1001"})
    def test_compression(self):
        msgs = [{"role": "user", "content": "我要退款 ORD1001 " + "长" * 500},
                {"role": "assistant", "content": "退款已提交 " + "长" * 500}] * 6
        self.assertTrue(should_compress(msgs, context_window=1000))
        new, did = compress(msgs, keep_rounds=3, context_window=1000)
        self.assertTrue(did); self.assertEqual(len(new), 7)  # 摘要+最近3轮
        self.assertIn("历史摘要", new[0]["content"]); self.assertIn("诉求", new[0]["content"])

if __name__ == "__main__":
    unittest.main()
