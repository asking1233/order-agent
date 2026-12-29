import os, tempfile, unittest
from src import permissions, guard, memory, db
from src.models import IntentResult
from src.agent import build_graph, run

class TestPermissions(unittest.TestCase):
    def test_read_allow(self): self.assertEqual(permissions.check("query_order"), "allow")
    def test_small_write_allow(self): self.assertEqual(permissions.check("execute_refund", 100), "allow")
    def test_big_write_approval(self): self.assertEqual(permissions.check("execute_refund", 1299), "approval")
    def test_hard_limit_deny(self): self.assertEqual(permissions.check("execute_refund", 99999, role="admin"), "deny")
    def test_unknown_tool_deny(self): self.assertEqual(permissions.check("drop_table"), "deny")

class TestGuard(unittest.TestCase):
    def test_hallucinated_order_rejected(self):
        r = guard.validate_intent("帮我退款", IntentResult(intent="refund", order_id="ORD1001", confidence=0.9))
        self.assertEqual(r.intent, "other")
    def test_hallucinated_amount_cleared(self):
        r = guard.validate_intent("ORD1001退款", IntentResult(intent="refund", order_id="ORD1001", amount=888, confidence=0.9))
        self.assertIsNone(r.amount)
    def test_low_confidence_fallback(self):
        r = guard.validate_intent("ORD1001退款89元", IntentResult(intent="refund", order_id="ORD1001", amount=89, confidence=0.3))
        self.assertEqual(r.intent, "other")
    def test_reply_grounding(self):
        self.assertTrue(guard.check_reply_grounding("退款89元已提交", {"refunded": 89.0}))
        self.assertFalse(guard.check_reply_grounding("退款999元已提交", {"refunded": 89.0}))

class TestMemory(unittest.TestCase):
    def test_long_term_memory_roundtrip(self):
        tmp = tempfile.mkdtemp(); path = os.path.join(tmp, "o.db"); db.init_db(path)
        memory.remember("u1", "prefer", "微信退款", path)
        self.assertEqual(memory.recall("u1", path)["prefer"], "微信退款")
        self.assertEqual(memory.recall("nobody", path), {})
    def test_agent_writes_memory(self):
        tmp = tempfile.mkdtemp(); path = os.path.join(tmp, "o.db")
        g = build_graph(db_path=path, checkpoint_path=os.path.join(tmp, "c.db"))
        out = g.invoke({"user_input": "订单ORD1003退款89元", "trace": [], "db_path": path,
                        "user_id": "u9", "idempotency_key": "m1"},
                       {"configurable": {"thread_id": "mem-1"}})
        self.assertIn("退款89", out["reply"])
        self.assertEqual(memory.recall("u9", path)["last_refund_order"], "ORD1003")

if __name__ == "__main__":
    unittest.main()
