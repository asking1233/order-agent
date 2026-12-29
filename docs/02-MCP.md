# MCP Server纵向连工具(src/mcp_server.py)
## 为什么做
MCP是2026工具接入事实标准(Claude Code/Cursor都支持)。把业务能力暴露为MCP Server,
外部Agent零改造调用——这是平台型Agent岗的核心能力,也是把存量系统Agent化的标准路径。
## 怎么实现
- stdio JSON-RPC 2.0:initialize(协议版本2025-06-18)/tools/list/tools/call/ping
- 工具:inputSchema声明参数;tools/call按name路由到tools.py,结果content[text]+isError
- 安全:退款经MCP仍走权限分级,>500元拒绝并提示走A2A审批——协议入口不同,权限底线一致
- 挂载:`{"mcpServers":{"order-agent":{"command":"python","args":["-m","src.mcp_server"]}}}`
- 说明:手写协议实现(无SDK依赖);生产可换官方mcp SDK或Streamable HTTP+OAuth2.1,工具定义不变
## 如何验证
```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"query_order","arguments":{"order_id":"ORD1001"}}}' \
 | python -m src.mcp_server
python -m unittest tests.test_architecture2026.TestMCP
```
## 面试30秒话术
"MCP和A2A分工:MCP纵向连工具,A2A横向连Agent。我把订单工具做成MCP Server,
任何支持MCP的客户端都能挂载;大额退款在协议层就拦截,权限不因入口不同而放松。"
