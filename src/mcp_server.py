"""MCP Server(纵向连工具):stdio JSON-RPC 2.0,实现MCP协议核心方法。
initialize/tools/list/tools/call/ping。外部Agent(Claude Code等)可直接挂载:
  {"mcpServers":{"order-agent":{"command":"python","args":["-m","src.mcp_server"]}}}
退款工具走权限分级:大额(>500)经MCP拒绝自动执行,须走A2A人工审批流。"""
import json, sys
from . import tools, permissions, config, db
db.init_db()

PROTOCOL_VERSION = "2025-06-18"
TOOLS = [
    {"name": "query_order", "description": "按订单号查询订单状态与金额",
     "inputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}},
                     "required": ["order_id"]}},
    {"name": "query_logistics", "description": "查询订单物流进度",
     "inputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}},
                     "required": ["order_id"]}},
    {"name": "execute_refund", "description": "执行退款(≤500元自动,大额须人工审批)",
     "inputSchema": {"type": "object",
                     "properties": {"order_id": {"type": "string"}, "amount": {"type": "number"},
                                    "idempotency_key": {"type": "string"}},
                     "required": ["order_id", "amount"]}},
]

def call_tool(name: str, args: dict) -> dict:
    if name == "query_order":
        return tools.query_order(args["order_id"])
    if name == "query_logistics":
        return tools.query_logistics(args["order_id"])
    if name == "execute_refund":
        amt = float(args["amount"])
        decision = permissions.check("execute_refund", amt)
        if decision != "allow":
            return {"ok": False, "error": f"金额{amt}元需人工审批(阈值{config.REFUND_APPROVAL_THRESHOLD}),"
                                          "请走A2A任务接口提交审批", "decision": decision}
        return tools.execute_refund(args["order_id"], amt, args.get("idempotency_key"))
    return {"ok": False, "error": f"unknown tool '{name}'"}

def handle(req: dict):
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        result = {"protocolVersion": PROTOCOL_VERSION,
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "order-agent", "version": "2.0.0"}}
    elif method == "notifications/initialized":
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        p = req.get("params") or {}
        out = call_tool(p.get("name", ""), p.get("arguments") or {})
        result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                  "isError": not out.get("ok", True)}
    else:
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}

def serve(stdin=None, stdout=None):
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line: continue
        try:
            resp = handle(json.loads(line))
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": f"parse error: {e}"}}
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n"); stdout.flush()

if __name__ == "__main__":
    serve()
