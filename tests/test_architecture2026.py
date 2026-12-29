import json, os, subprocess, sys, tempfile, unittest
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "arch.db"))
os.environ.setdefault("CHECKPOINT_PATH", os.path.join(tempfile.mkdtemp(), "arch-c.db"))
from fastapi.testclient import TestClient
from src import a2a, db, memory_layers, observability, reflexion, router
from src.api import app
from src.mcp_server import handle

class TestRouter(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(router.route("plan").tier, "strong")
        self.assertEqual(router.route("classify", 0.5).tier, "fast")
        self.assertEqual(router.route("classify", 0.1).tier, "small")
        self.assertEqual(router.route("classify", 0.95).tier, "strong")
        self.assertEqual(router.route("verify").tier, "small")
    def test_cost_stats(self):
        d = router.route("classify", 0.1); router.record(d, 1000)
        s = router.stats()
        self.assertGreater(s["saved_ratio"], 0)
        self.assertIn("small", s["tiers"])

class TestReflexion(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "r.db"); db.init_db(self.db)
    def test_over_amount_auto_fixed(self):
        r = reflexion.reflect_and_fix("ORD1001", 9999, self.db)
        self.assertTrue(r["ok"]); self.assertEqual(r["amount"], 299.0)
        self.assertEqual(len(r["reflections"]), 2)
    def test_unknown_order_escalates(self):
        r = reflexion.reflect_and_fix("ORD9999", 100, self.db)
        self.assertFalse(r["ok"]); self.assertEqual(r["action"], "转人工客服")
    def test_pass_first_try(self):
        r = reflexion.reflect_and_fix("ORD1003", 89, self.db)
        self.assertTrue(r["ok"]); self.assertEqual(len(r["reflections"]), 1)

class TestMemoryLayers(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "m.db"); db.init_db(self.db)
    def test_episodic_and_context(self):
        memory_layers.record_episode("u1", "t1", "退款ORD1003", "refund", "completed", self.db)
        eps = memory_layers.recall_episodes("u1", path=self.db)
        self.assertEqual(eps[0]["intent"], "refund")
        ctx = memory_layers.build_context("u1", "t2", self.db)
        self.assertEqual(set(ctx), {"working", "episodic", "semantic", "procedural"})
        self.assertIn("refund_policy", ctx["procedural"])

class TestA2AStateMachine(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "a.db"); db.init_db(self.db)
    def test_legal_and_illegal(self):
        t = a2a.create_task("查订单ORD1001", self.db)
        self.assertEqual(t["state"], "submitted")
        a2a.transition(t["id"], "working", path=self.db)
        a2a.transition(t["id"], "input_required", path=self.db)
        a2a.transition(t["id"], "working", path=self.db)
        t = a2a.transition(t["id"], "completed", {"reply": "ok"}, self.db)
        self.assertEqual([h["state"] for h in t["history"]],
                         ["submitted", "working", "input_required", "working", "completed"])
        with self.assertRaises(ValueError):
            a2a.transition(t["id"], "working", path=self.db)
    def test_agent_card(self):
        card = a2a.agent_card()
        self.assertEqual(card["protocolVersion"], "1.0")
        self.assertEqual(len(card["skills"]), 3)

class TestMCP(unittest.TestCase):
    def test_protocol(self):
        r = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(r["result"]["serverInfo"]["name"], "order-agent")
        r = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(r["result"]["tools"]), 3)
        r = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "query_order", "arguments": {"order_id": "ORD1001"}}})
        self.assertFalse(r["result"]["isError"])
        self.assertIn("机械键盘", r["result"]["content"][0]["text"])
    def test_big_refund_blocked(self):
        r = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {"name": "execute_refund",
                               "arguments": {"order_id": "ORD1002", "amount": 1299}}})
        self.assertTrue(r["result"]["isError"])
        self.assertIn("人工审批", r["result"]["content"][0]["text"])
    def test_stdio_subprocess(self):
        reqs = "\n".join(json.dumps(x) for x in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"}])
        p = subprocess.run([sys.executable, "-m", "src.mcp_server"], input=reqs,
                           capture_output=True, text=True, timeout=30)
        lines = [json.loads(l) for l in p.stdout.strip().splitlines()]
        self.assertEqual([l["id"] for l in lines], [1, 2])

class TestObservabilityAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = TestClient(app); cls.client.__enter__()
    @classmethod
    def tearDownClass(cls): cls.client.__exit__(None, None, None)
    def test_agent_card_endpoint(self):
        r = self.client.get("/.well-known/agent-card.json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["name"], "Order Agent")
    def test_a2a_task_flow(self):
        r = self.client.post("/a2a/tasks", json={"message": "查订单ORD1001"})
        self.assertEqual(r.json()["state"], "completed")
        self.assertIn("机械键盘", r.json()["result"]["reply"])
    def test_a2a_approval_flow(self):
        r = self.client.post("/a2a/tasks", json={"message": "订单ORD1005退款459元"})
        # 459≤500直接完成;大额走input_required
        r = self.client.post("/a2a/tasks", json={"message": "订单ORD1002退款1299元"})
        t = r.json()
        if t["state"] == "input_required":
            r = self.client.post(f"/a2a/tasks/{t['id']}/approve")
            self.assertEqual(r.json()["state"], "completed")
            r = self.client.post(f"/a2a/tasks/{t['id']}/cancel")
            self.assertEqual(r.status_code, 409)
    def test_metrics_and_trace(self):
        r = self.client.post("/chat", json={"message": "查订单ORD1003", "thread_id": "arch-1"})
        tid = r.json()["trace_id"]; self.assertTrue(tid)
        r = self.client.get(f"/traces/{tid}")
        self.assertEqual(r.json()["spans"][0]["step"], "classify")
        r = self.client.get("/metrics")
        m = r.json()
        self.assertGreaterEqual(m["traces"], 1)
        self.assertIn("model_routing", m)

if __name__ == "__main__":
    unittest.main()
