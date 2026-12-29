import os, tempfile, unittest
from langgraph.types import Command
from src.agent import build_graph, run
from src.models import IntentResult
from pydantic import ValidationError

class TestAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "o.db")
        self.g = build_graph(db_path=self.db, checkpoint_path=os.path.join(self.tmp, "c.db"))
    def invoke(self, text, tid):
        return self.g.invoke({"user_input": text, "trace": [], "db_path": self.db,
                              "idempotency_key": tid}, {"configurable": {"thread_id": tid}})
    def test_query(self):
        self.assertIn("机械键盘", run("查订单ORD1001", graph=self.g, db_path=self.db)["reply"])
    def test_logistics(self):
        self.assertIn("转运中心", run("ORD1001快递到哪了", graph=self.g, db_path=self.db)["reply"])
    def test_small_refund_direct(self):
        r = run("订单ORD1003退款89元", graph=self.g, db_path=self.db)
        self.assertIn("退款89", r["reply"]); self.assertNotIn("__interrupt__", r)
    def test_big_refund_approval_pass(self):
        cfg = {"configurable": {"thread_id": "t1"}}
        out = self.invoke("订单ORD1002退款1299元", "t1")
        self.assertIn("__interrupt__", out)
        out = self.g.invoke(Command(resume=True), cfg)
        self.assertIn("退款1299", out["reply"])
    def test_big_refund_rejected(self):
        cfg = {"configurable": {"thread_id": "t2"}}
        self.invoke("订单ORD1002退款1299元", "t2")
        out = self.g.invoke(Command(resume=False), cfg)
        self.assertIn("未通过", out["reply"])
    def test_missing_order_id_fallback(self):
        self.assertIn("请提供订单号", run("我要退款", graph=self.g, db_path=self.db)["reply"])
    def test_unknown_order(self):
        self.assertIn("不存在", run("查订单ORD9999", graph=self.g, db_path=self.db)["reply"])
    def test_structured_output_validation(self):
        with self.assertRaises(ValidationError):
            IntentResult(intent="refund", order_id="bad", confidence=2)

if __name__ == "__main__":
    unittest.main()
