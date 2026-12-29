"""演示:查订单/物流/小额退款直通/大额退款人工审批(interrupt+resume)。"""
from langgraph.types import Command
from src.agent import build_graph, run

if __name__ == "__main__":
    g = build_graph()
    for text in ["查一下订单ORD1001状态", "ORD1001物流到哪了", "订单ORD1003退款89元"]:
        print(text, "=>", run(text, graph=g)["reply"])
    cfg = {"configurable": {"thread_id": "big-refund"}}
    out = g.invoke({"user_input": "订单ORD1002退款1299元", "trace": []}, cfg)
    print("大额退款挂起,待审批:", out["__interrupt__"][0].value)
    out = g.invoke(Command(resume=True), cfg)
    print("审批通过后:", out["reply"], "| trace:", out["trace"])
