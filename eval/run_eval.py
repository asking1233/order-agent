"""评测:12用例测意图识别+端到端回复,输出准确率。Agent用评测代替断言。"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src.agent import build_graph, run
from src.llm import classify

CASES = [
    ("查一下订单ORD1001状态", "query_order", "机械键盘"),
    ("ORD1002订单状态", "query_order", "显示器"),
    ("查订单ORD9999", "query_order", "不存在"),
    ("ORD1001物流到哪了", "logistics", "转运中心"),
    ("ORD1003快递发货了吗", "logistics", "备货"),
    ("ORD9999物流", "logistics", "不存在"),
    ("订单ORD1003退款89元", "refund", "退款89"),
    ("ORD1001退货退款299元", "refund", "退款299"),
    ("我要退款", "refund", "请提供订单号"),
    ("今天天气怎么样", "other", "请提供订单号"),
    ("你好", "other", "请提供订单号"),
    ("帮我查ORD1002买了什么", "query_order", "显示器"),
]

if __name__ == "__main__":
    import tempfile, os as _os
    _t=tempfile.mkdtemp(); _db=_os.path.join(_t,"o.db")
    g = build_graph(db_path=_db, checkpoint_path=_os.path.join(_t,"c.db")); intent_ok = reply_ok = 0
    for text, exp_intent, exp_sub in CASES:
        i = classify(text).intent
        r = run(text, thread_id=text, graph=g, db_path=_db)["reply"]
        intent_ok += i == exp_intent; reply_ok += exp_sub in r
        print(f"{'OK ' if i==exp_intent and exp_sub in r else 'FAIL'} {text} -> {i} | {r}")
    n = len(CASES)
    print(f"\n意图准确率 {intent_ok}/{n}={intent_ok/n:.1%}  端到端准确率 {reply_ok}/{n}={reply_ok/n:.1%}")
