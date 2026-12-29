# MCP Server 纵向连工具（`src/mcp_server.py`）

## 目录

- [为什么做](#为什么做)
- [怎么实现](#怎么实现)
- [如何验证](#如何验证)
- [面试 30 秒话术](#面试-30-秒话术)

## 为什么做

MCP 是 2026 工具接入事实标准（Claude Code / Cursor 都支持）。把业务能力暴露为 MCP Server，外部 Agent 零改造调用——这是平台型 Agent 岗的核心能力，也是把存量系统 Agent 化的标准路径。

## 怎么实现

| 环节 | 实现 |
| --- | --- |
| 协议 | stdio JSON-RPC 2.0：`initialize`（协议版本 2025-06-18）/ `tools/list` / `tools/call` / `ping` |
| 工具定义 | `inputSchema` 声明参数；`tools/call` 按 `name` 路由到 `tools.py`，结果 `content[text]` + `isError` |
| 安全 | 退款经 MCP 仍走权限分级，>500 元拒绝并提示走 A2A 审批——协议入口不同，权限底线一致 |
| 说明 | 手写协议实现（无 SDK 依赖）；生产可换官方 mcp SDK 或 Streamable HTTP + OAuth 2.1，工具定义不变 |

挂载配置：

```json
{
  "mcpServers": {
    "order-agent": {
      "command": "python",
      "args": ["-m", "src.mcp_server"]
    }
  }
}
```

## 如何验证

```bash
printf '%s\n' \
  '{"jsonrpc": "2.0", "id": 1, "method": "initialize"}' \
  '{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}' \
  '{"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "query_order", "arguments": {"order_id": "ORD1001"}}}' \
  | python -m src.mcp_server

python -m unittest tests.test_architecture2026.TestMCP
```

## 面试 30 秒话术

> 「MCP 和 A2A 分工：MCP 纵向连工具，A2A 横向连 Agent。我把订单工具做成 MCP Server，任何支持 MCP 的客户端都能挂载；大额退款在协议层就拦截，权限不因入口不同而放松。」
