import os, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "api.db"))
os.environ.setdefault("CHECKPOINT_PATH", os.path.join(tempfile.mkdtemp(), "api-c.db"))
from fastapi.testclient import TestClient
from langgraph.types import Command
from src import db, tools
from src.agent import build_graph
from src.api import app

class TestDBTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.db = os.path.join(self.tmp, "o.db")
        db.init_db(self.db)
    def test_seed_and_crud(self):
        self.assertEqual(len(db.list_orders(self.db)), 5)
        self.assertEqual(db.get_order("ORD1001", self.db)["item"], "机械键盘")
    def test_refund_idempotent(self):
        a = tools.execute_refund("ORD1003", 89, "key-1", self.db)
        b = tools.execute_refund("ORD1003", 89, "key-1", self.db)
        self.assertTrue(a["ok"] and b["ok"]); self.assertTrue(b["idempotent_replay"])
        self.assertEqual(a["refund_id"], b["refund_id"])
        self.assertEqual(db.get_order("ORD1003", self.db)["refunded_amount"], 89)
    def test_refund_over_amount_rejected(self):
        r = tools.execute_refund("ORD1003", 1000, "key-2", self.db)
        self.assertFalse(r["ok"]); self.assertIn("超过", r["error"])
    def test_refund_cumulative_cap(self):
        tools.execute_refund("ORD1001", 200, "k3", self.db)
        r = tools.execute_refund("ORD1001", 200, "k4", self.db)
        self.assertFalse(r["ok"])
    def test_refund_zero_rejected(self):
        self.assertFalse(tools.execute_refund("ORD1001", 0, "k5", self.db)["ok"])
    def test_restart_recovers_pending_approval(self):
        ck = os.path.join(self.tmp, "c.db")
        g1 = build_graph(db_path=self.db, checkpoint_path=ck)
        cfg = {"configurable": {"thread_id": "restart-1"}}
        out = g1.invoke({"user_input": "订单ORD1002退款1299元", "trace": [],
                         "db_path": self.db, "idempotency_key": "restart-key"}, cfg)
        self.assertIn("__interrupt__", out)
        del g1  # 模拟进程重启:新graph实例,同checkpoint文件
        g2 = build_graph(db_path=self.db, checkpoint_path=ck)
        out = g2.invoke(Command(resume=True), cfg)
        self.assertIn("退款1299", out["reply"])
        self.assertEqual(db.get_order("ORD1002", self.db)["status"], "已退款")
    def test_concurrent_session_isolation(self):
        ck = os.path.join(self.tmp, "c2.db")
        g = build_graph(db_path=self.db, checkpoint_path=ck)
        def work(i):
            cfg = {"configurable": {"thread_id": f"sess-{i}"}}
            out = g.invoke({"user_input": "订单ORD1004退款5999元", "trace": [],
                            "db_path": self.db, "idempotency_key": f"cc-{i}"}, cfg)
            assert "__interrupt__" in out
            return g.invoke(Command(resume=(i % 2 == 0)), cfg)["reply"]
        with ThreadPoolExecutor(max_workers=4) as ex:
            replies = list(ex.map(work, range(4)))
        self.assertIn("退款5999", replies[0]); self.assertIn("未通过", replies[1])

class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = TestClient(app); cls.client.__enter__()
    @classmethod
    def tearDownClass(cls): cls.client.__exit__(None, None, None)
    def test_health(self):
        r = self.client.get("/health"); self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")
    def test_chat_query(self):
        r = self.client.post("/chat", json={"message": "查订单ORD1001", "thread_id": "api-1"})
        self.assertEqual(r.json()["status"], "completed")
        self.assertIn("机械键盘", r.json()["reply"])
    def test_chat_big_refund_then_approve(self):
        r = self.client.post("/chat", json={"message": "订单ORD1004退款5999元", "thread_id": "api-2"},
                             headers={"Idempotency-Key": "api-big-1"})
        self.assertEqual(r.json()["status"], "pending_approval")
        r = self.client.post("/threads/api-2/approve")
        self.assertIn("退款5999", r.json()["reply"])
        r = self.client.post("/threads/api-2/approve")
        self.assertEqual(r.status_code, 409)
    def test_chat_reject(self):
        self.client.post("/chat", json={"message": "订单ORD1002退款1299元", "thread_id": "api-3"})
        r = self.client.post("/threads/api-3/reject")
        self.assertIn("未通过", r.json()["reply"])
    def test_orders_endpoint_and_404(self):
        self.assertEqual(self.client.get("/orders/ORD1001").status_code, 200)
        self.assertEqual(self.client.get("/orders/ORD9999").status_code, 404)
    def test_validation_error(self):
        self.assertEqual(self.client.post("/chat", json={"message": ""}).status_code, 422)
    def test_thread_state(self):
        self.client.post("/chat", json={"message": "订单ORD1002退款1299元", "thread_id": "api-4"})
        r = self.client.get("/threads/api-4")
        self.assertEqual(r.json()["pending"], ["approval"])

if __name__ == "__main__":
    unittest.main()
