# Order Agent — LangGraph 订单处理 Agent

可落地的 Agent 开发作品集：查订单 / 查物流 / 退款，大额退款人工审批。无 API key 可运行（Mock 模型），设 `OPENAI_API_KEY` 自动切真实模型结构化输出。

## 目录

- [架构](#架构)
- [与传统开发的区别（面试讲法）](#与传统开发的区别面试讲法)
- [对应招聘技能点（杭州样本）](#对应招聘技能点杭州样本)
- [运行](#运行)
- [项目结构](#项目结构)
- [生产级升级（v1.0）](#生产级升级v10)
- [面试考点对照（阿里 / 字节 Agent 面试题）](#面试考点对照阿里--字节-agent-面试题)
- [2026 架构对照（v2.0）](#2026-架构对照v20)

## 架构
```mermaid
flowchart TD
    A[用户输入] --> B[classify 意图识别<br/>Pydantic结构化输出]
    B -->|query_order| C[工具:查订单]
    B -->|logistics| D[工具:查物流]
    B -->|refund ≤500元| E[工具:执行退款]
    B -->|refund >500元| F[interrupt 人工审批<br/>checkpoint挂起]
    F -->|批准 Command resume| E
    F -->|拒绝| G[拒绝回复]
    B -->|other/缺订单号| H[兜底追问]
    C & D & E & G & H --> I[回复]
```

## 与传统开发的区别（面试讲法）
1. **控制流**:传统代码写死分支;Agent由模型决策+代码路由兜底(条件边)。
2. **概率接口**:LLM输出不确定,用Pydantic结构化输出收敛为确定类型,校验失败走兜底。
3. **工具调用**:模型不直接操作业务,经工具层调用,权限/金额阈值在代码侧控制。
4. **状态持久化**:checkpoint保存图状态,interrupt挂起等人工审批,跨请求恢复——传统同步接口做不到。
5. **评测代替断言**:`eval/run_eval.py` 12用例测意图+端到端准确率,改提示词/模型后回归。

## 对应招聘技能点（杭州样本）
LangGraph / Agent开发 / 工具调用 / 结构化输出 / 人工审核(HITL) / checkpoint / Agent评测 / Python

## 运行
```bash
pip install -r requirements.txt
python main.py                  # 演示:含大额退款审批挂起与恢复
python -m unittest discover tests -v
python eval/run_eval.py         # 评测准确率
# 真实模型: pip install langchain-openai && OPENAI_API_KEY=sk-... python main.py
```

## 项目结构

```text
src/models.py  Pydantic结构化输出模型
src/llm.py     意图分类(Mock/真实模型切换)
src/tools.py   Mock业务工具(替换为微服务调用接口不变)
src/agent.py   LangGraph图:节点/条件路由/interrupt/checkpoint
eval/          评测脚本
tests/         单元测试
```

## 生产级升级（v1.0）
- **FastAPI服务**:`uvicorn app:app --port 8000`,或`docker compose up --build`
- **SQLite持久化**:订单/退款表(WAL+事务),SqliteSaver checkpoint,进程重启后挂起审批可恢复
- **退款幂等**:`Idempotency-Key`头/退款表唯一键,重复请求返回同一refund_id不重复扣款;累计退款≤订单金额校验
- **工程化**:Dockerfile(非root+healthcheck)、docker-compose、.env.example、JSON结构化日志(request_id/耗时)、统一错误处理、依赖锁定版本

### API
| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /health | 健康检查 |
| POST | /chat | {message, thread_id};大额退款返回status=pending_approval |
| POST | /threads/{id}/approve | 批准挂起退款(无挂起返回409) |
| POST | /threads/{id}/reject | 拒绝 |
| GET | /threads/{id} | 会话状态/待审批节点 |
| GET | /orders, /orders/{id} | 订单查询 |

```bash
curl -X POST localhost:8000/chat -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: req-001' -d '{"message":"订单ORD1002退款1299元","thread_id":"t1"}'
curl -X POST localhost:8000/threads/t1/approve
```
配置见.env.example(DB_PATH/CHECKPOINT_PATH/REFUND_APPROVAL_THRESHOLD)。
测试22个:API/幂等/累计上限/重启恢复/并发会话隔离。`python -m unittest discover tests`

## 面试考点对照（阿里 / 字节 Agent 面试题）

> 每题统一结构：**题目 → 答法 → 代码位置 → 30 秒话术**。
> 考点来源：阿里 / 字节 Agent 面试题 8 道 + 其他高频考点。

### 目录

- [Q1 Agent 项目做了什么](#q1-agent-项目做了什么)
- [Q2 循环执行怎么设计](#q2-循环执行怎么设计)
- [Q3 框架工具调用 vs Prompt 控制输出](#q3-框架工具调用-vs-prompt-控制输出)
- [Q4 System Prompt 怎么分层](#q4-system-prompt-怎么分层)
- [Q5 调用 LLM 的全过程](#q5-调用-llm-的全过程)
- [Q6 Tool 何时发给 LLM、何时执行](#q6-tool-何时发给-llm何时执行)
- [Q7 怎么知道该调用哪个 Tool](#q7-怎么知道该调用哪个-tool)
- [Q8 记忆压缩怎么做](#q8-记忆压缩怎么做)
- [其他高频考点](#其他高频考点)
- [2026 架构对照（v2.0）](#2026-架构对照v20)

---

### Q1 Agent 项目做了什么

| 项 | 内容 |
| --- | --- |
| **答法** | 订单客服 Agent，双引擎：LangGraph 图引擎（生产主线）+ 手写引擎（展示底层原理）。多模型接入走 OpenAI 兼容抽象层，换 `base_url` / `model` 即可接 DeepSeek / Qwen / GLM，无 key 时降级规则 Mock。Tool + MCP：工具注册表可导出 OpenAI function 与 MCP `inputSchema` 两种定义。 |
| **代码位置** | `src/agent.py`（LangGraph 图）、`src/engine.py`（手写引擎）、`src/llm_client.py`（多模型抽象层）、`src/llm.py`（Mock 降级）、`engine.ToolRegistry.definitions` / `mcp_definitions` |
| **30 秒话术** | 「我做的是订单客服 Agent，LangGraph 编排 + 手写引擎双实现；模型层是 OpenAI 兼容抽象，可切换国产模型；工具注册表同时导出 OpenAI 和 MCP 两种定义，外部 Agent 也能挂载。」 |

### Q2 循环执行怎么设计

| 项 | 内容 |
| --- | --- |
| **答法** | `while` 循环，每轮先查预算：token 用量达上限 80% 即停并返回 budget 兜底；`max_iterations=10` 防死循环，超限转人工；模型不再返回 `tool_calls` 即视为任务完成。 |
| **代码位置** | `src/engine.py` → `AgentEngine.run` |
| **验证** | `test_budget_guard`、`test_max_iterations_guard` |
| **30 秒话术** | 「循环退出由模型决定，但兜底由代码控制：token 预算 80% 熔断、迭代次数上限防死循环，超限不硬跑、转人工。」 |

### Q3 框架工具调用 vs Prompt 控制输出

| 项 | 内容 |
| --- | --- |
| **答法** | 用框架原生 `tool_calls` 结构化协议，不靠 Prompt 让模型输出 JSON 再正则解析（脆弱、易碎）。SSE 流式下 `tool_calls` 分片到达，按 `index` 拼接 `name` / `arguments` 碎片，组装完整后再 `json.loads`。 |
| **代码位置** | `src/llm_client.py` → `parse_sse` |
| **30 秒话术** | 「工具调用走原生协议不走 Prompt 约定；流式分片按 index 累积组装，完整后才解析执行，避免半截 JSON。」 |

### Q4 System Prompt 怎么分层

| 项 | 内容 |
| --- | --- |
| **答法** | 7 层动态拼装：角色 / 边界 / 工具规范 / 业务规则 / 输出格式 / 租户 / 会话。三级覆盖：`system < tenant < session`，`assemble()` 按优先级合并。 |
| **代码位置** | `src/prompt.py` → `assemble()` |
| **30 秒话术** | 「Prompt 不是一坨字符串，是分层组装：系统层定底线、租户层定业务、会话层定上下文，低层不能覆盖高层的安全规则。」 |

### Q5 调用 LLM 的全过程

| 项 | 内容 |
| --- | --- |
| **答法** | ① 上下文构建：分层 Prompt + 压缩后历史 + 工具定义；② SSE 解析：逐事件读取 `data:`；③ `reasoning_content` 与 `content` 分离存放，推理过程不进用户回复；④ `usage` 透传做预算统计。 |
| **代码位置** | `src/llm_client.py` → `parse_sse`、`src/prompt.py`、`src/compression.py` |
| **30 秒话术** | 「全过程四步：组上下文、发请求、流式解析、回填工具结果。思考与回复靠字段分离，token 用量全程统计喂给预算熔断。」 |

### Q6 Tool 何时发给 LLM、何时执行

| 项 | 内容 |
| --- | --- |
| **答法** | 工具定义**每轮请求都带**（模型无状态，中途动态注册的新工具下一轮即可感知）；模型返回 `tool_calls` 后引擎才执行，结果以 `role=tool` 回填下一轮。动态注册：`register` / `unregister` 运行时增删。多 tool 并行：`ThreadPoolExecutor` + 双重超时（单工具 5s / 整批 15s）。 |
| **代码位置** | `src/engine.py` → `ToolRegistry`、`chat_stream` 的 `tools` 参数 |
| **30 秒话术** | 「定义每轮都发、执行在模型决策之后；工具可运行时动态注册，多调用并行执行且有双重超时，单个超时不拖垮整批。」 |

### Q7 怎么知道该调用哪个 Tool

| 项 | 内容 |
| --- | --- |
| **答法** | 按 `tool_call` 的 `name` 字段路由到注册表。幻觉出不存在的工具名不崩溃：返回 `unknown tool` + 可用工具列表作为 tool 结果，模型下一轮自我纠正。 |
| **代码位置** | `src/engine.py` → `ToolRegistry` 路由 |
| **验证** | `test_unknown_tool_self_correct` |
| **30 秒话术** | 「靠 name 字段查注册表路由；模型幻觉工具名时不抛异常，把错误和可用列表回填给它，让它自己改对。」 |

### Q8 记忆压缩怎么做

| 项 | 内容 |
| --- | --- |
| **答法** | 达上下文窗口 90% 触发；保留最近 3 轮原文不动，更早对话压成摘要，摘要保留四字段：诉求 / 已完成 / 共识 / 未解决；目标压到原来的 20%–30%。生产环境换 LLM 摘要 + tiktoken 精确计数，接口不变。 |
| **代码位置** | `src/compression.py` |
| **30 秒话术** | 「90% 阈值触发、保留最近 3 轮、旧对话压成四字段摘要。分割点落在 user 消息边界，不拆开 tool_call 和 tool_result。」 |

---

### 其他高频考点

| 考点 | 答法 | 代码位置 |
| --- | --- | --- |
| **ReAct** | `classify`（Reason）→ 工具节点（Act）→ 结果回填；`agent.py` 节点即 ReAct 步，`engine.py` 为显式循环版 | `src/agent.py`、`src/engine.py` |
| **RAG** | 订单数据走结构化 DB 查询（比向量检索更准）；扩展方案：政策 / FAQ 文档切块 → embedding → 向量库 → 检索引用溯源，作为 `query_policy` 工具注册进 registry | 扩展方案 |
| **记忆分层** | 短期 = thread checkpoint（SqliteSaver）；长期 = `user_memory` 表；语义记忆扩展：历史对话向量化按相似度召回。详见 [docs/05-记忆四层.md](docs/05-记忆四层.md) | `src/memory.py`、`src/memory_layers.py` |
| **规划** | 当前为单步意图路由；复杂任务扩展 Plan-and-Execute：先生成子任务列表再逐个执行，失败重规划 | 扩展方案 |
| **评测** | 12 用例测意图准确率 + 端到端准确率，改 Prompt / 模型后回归 | `eval/run_eval.py` |
| **幻觉控制** | 订单号 / 金额必须在原文出现；低置信度兜底追问；回复金额与工具结果做 grounding 校验 | `src/guard.py` |
| **安全权限** | 工具分级 READ / WRITE / CRITICAL；白名单默认拒绝；金额硬上限；大额 `interrupt` 人工审批；退款幂等键 | `src/permissions.py` |
| **多 Agent** | 扩展方案：supervisor 路由到售前 / 售后 / 财务子 Agent，各自独立工具集与 Prompt，共享 checkpoint 状态；横向协作协议见 [docs/01-A2A.md](docs/01-A2A.md) | `src/a2a.py` |

---

## 2026 架构对照（v2.0）

四层架构 Reasoning / Orchestration / Memory / Tool Integration + 双协议 MCP（纵向）/ A2A（横向）。
分模块详细文档（为什么做 / 怎么实现 / 如何验证 / 面试话术）见 [`docs/`](docs/)。

| 2026 架构要点 | 本项目实现 | 验证 |
| --- | --- | --- |
| A2A 横向协作 | `src/a2a.py` agent-card 发现 + 8 状态 Task 状态机，大额退款 = `input_required` | `curl /.well-known/agent-card.json`；`POST /a2a/tasks` |
| MCP 纵向连工具 | `src/mcp_server.py` stdio JSON-RPC：`initialize` / `tools/list` / `tools/call` | `python -m src.mcp_server` |
| 异构模型路由 | `src/router.py` strong / fast / small 三档 + 复杂度修正 + 成本统计 | `curl /metrics` 看 `saved_ratio` |
| Reflexion 自检 | `src/reflexion.py` 退款前自检，超额自动修正，上限 2 次转人工 | `/chat` 响应 `reflections` 字段 |
| 记忆四层 | working = checkpoint / episodic = 摘要表 / semantic = 偏好 / procedural = `skills/*.md` | `src/memory_layers.build_context()` |
| Context Engineering | 四层记忆结构化组装 + 分层 Prompt | `src/prompt.py`、[docs/05](docs/05-记忆四层.md) |
| 可观测性 | `src/observability.py` trace_id + span 落库，`/metrics` + `/traces` | `curl /metrics` |
| ReAct / Plan / Reflexion 模式 | ReAct = classify → 工具；Reflexion = 自检节点；Plan-and-Execute / ReWOO / Deep Agents 取舍见 docs/00 | [docs/00](docs/00-架构总览.md) |

测试 57 个全过（新增 15 个架构测试），评测 12/12。

```bash
python -m unittest discover tests
python eval/run_eval.py
```
