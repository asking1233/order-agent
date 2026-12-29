# Order Agent — LangGraph订单处理Agent

可落地的Agent开发作品集:查订单/查物流/退款,大额退款人工审批。无API key可运行(Mock模型),设`OPENAI_API_KEY`自动切真实模型结构化输出。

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

## 与传统开发的区别(面试讲法)
1. **控制流**:传统代码写死分支;Agent由模型决策+代码路由兜底(条件边)。
2. **概率接口**:LLM输出不确定,用Pydantic结构化输出收敛为确定类型,校验失败走兜底。
3. **工具调用**:模型不直接操作业务,经工具层调用,权限/金额阈值在代码侧控制。
4. **状态持久化**:checkpoint保存图状态,interrupt挂起等人工审批,跨请求恢复——传统同步接口做不到。
5. **评测代替断言**:`eval/run_eval.py` 12用例测意图+端到端准确率,改提示词/模型后回归。

## 对应招聘技能点(杭州样本)
LangGraph / Agent开发 / 工具调用 / 结构化输出 / 人工审核(HITL) / checkpoint / Agent评测 / Python

## 运行
```bash
pip install -r requirements.txt
python main.py                  # 演示:含大额退款审批挂起与恢复
python -m unittest discover tests -v
python eval/run_eval.py         # 评测准确率
# 真实模型: pip install langchain-openai && OPENAI_API_KEY=sk-... python main.py
```

## 结构
```
src/models.py  Pydantic结构化输出模型
src/llm.py     意图分类(Mock/真实模型切换)
src/tools.py   Mock业务工具(替换为微服务调用接口不变)
src/agent.py   LangGraph图:节点/条件路由/interrupt/checkpoint
eval/          评测脚本
tests/         单元测试
```

## 下一步扩展
RAG知识库接入、MCP工具协议、Postgres checkpointer、FastAPI部署、LangSmith tracing。

## 生产级升级(v1.0)
- **FastAPI服务**:`uvicorn app:app --port 8000`,或`docker compose up --build`
- **SQLite持久化**:订单/退款表(WAL+事务),SqliteSaver checkpoint,进程重启后挂起审批可恢复
- **退款幂等**:`Idempotency-Key`头/退款表唯一键,重复请求返回同一refund_id不重复扣款;累计退款≤订单金额校验
- **工程化**:Dockerfile(非root+healthcheck)、docker-compose、.env.example、JSON结构化日志(request_id/耗时)、统一错误处理、依赖锁定版本

### API
| 方法 | 路径 | 说明 |
|---|---|---|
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

## 面试考点对照(阿里/字节Agent面试题)
**Q1 Agent项目做了什么?** 订单客服Agent双引擎:LangGraph图引擎(src/agent.py,生产主线)+手写引擎(src/engine.py,展示底层原理)。多模型接入:OpenAI兼容抽象层(src/llm_client.py,换base_url/model接DeepSeek/Qwen/GLM),无key降级规则Mock(src/llm.py)。Tool+MCP:工具注册表导出OpenAI function与MCP inputSchema两种定义(engine.ToolRegistry.definitions/mcp_definitions)。
**Q2 循环执行设计?** engine.AgentEngine.run:while循环,每轮先查预算(token用量达上限80%停,返回budget兜底),max_iterations=10防死循环(超限转人工),无tool_calls即结束。测试:test_budget_guard/test_max_iterations_guard。
**Q3 框架工具调用 vs Prompt控制?** 用框架原生tool_calls结构化协议,不靠Prompt让模型输出JSON再正则解析(脆弱)。SSE流式分片组装:llm_client.parse_sse按index拼接tool_calls的name/arguments碎片,组装完再json.loads。
**Q4 System Prompt分层?** src/prompt.py:7层(角色/边界/工具规范/业务规则/输出格式/租户/会话),三级覆盖system<tenant<session,assemble()动态拼装。
**Q5 调用LLM全过程?** 上下文构建=分层Prompt+历史(压缩后)+工具定义;SSE解析=parse_sse;reasoning_content与content分离存放,推理不进用户回复;usage透传做预算统计。
**Q6 Tool何时发/何时执行?** 每轮请求都带工具定义(chat_stream的tools参数,模型无状态);模型返回tool_calls后引擎才执行,结果以role=tool回填下一轮。动态注册:registry.register/unregister运行时增删。多tool并行:ThreadPoolExecutor+双重超时(单工具5s/整批15s)。
**Q7 怎么知道调用哪个Tool?** 按tool_call的name字段路由到注册表;幻觉工具名不崩溃,返回unknown tool+可用列表作为tool结果,模型下一轮自纠(test_unknown_tool_self_correct)。
**Q8 记忆压缩?** src/compression.py:达上下文窗口90%触发,保留最近3轮原文,旧对话压成摘要(诉求/已完成/共识/未解决四字段),目标20-30%。生产换LLM摘要+ tiktoken精确计数,接口不变。

### 其他高频考点
- **ReAct**:classify(Reason)→工具节点(Act)→结果回填,agent.py节点即ReAct步;engine版为显式循环。
- **RAG**:本项目订单数据走结构化DB查询(比向量检索更准);扩展方案:政策/FAQ文档切块→embedding→向量库→检索引用溯源,作为query_policy工具注册进registry。
- **记忆分层**:短期=thread checkpoint(SqliteSaver);长期=user_memory表(src/memory.py);语义记忆扩展:历史对话向量化按相似度召回。
- **规划**:当前为单步意图路由;复杂任务扩展plan-and-execute:先生成子任务列表再逐个执行,失败重规划。
- **评测**:eval/run_eval.py 12用例意图+端到端准确率;改Prompt/模型后回归。
- **幻觉控制**:src/guard.py订单号/金额必须在原文出现、低置信度兜底、回复金额与工具结果grounding校验。
- **安全权限**:src/permissions.py工具分级READ/WRITE/CRITICAL、白名单默认拒绝、金额硬上限、大额interrupt人工审批、退款幂等键。
- **多Agent**:扩展方案:supervisor路由到售前/售后/财务子Agent,各自独立工具集与Prompt,共享checkpoint状态。

## 2026架构对照(v2.0)
四层架构 Reasoning/Orchestration/Memory/Tool Integration + 双协议 MCP(纵向)/A2A(横向)。
分模块详细文档(为什么做/怎么实现/如何验证/面试话术)见 `docs/`。

| 2026架构要点 | 本项目实现 | 验证 |
|---|---|---|
| A2A横向协作 | `src/a2a.py` agent-card发现+8状态Task状态机,大额退款=input_required | `curl /.well-known/agent-card.json`;`POST /a2a/tasks` |
| MCP纵向连工具 | `src/mcp_server.py` stdio JSON-RPC,initialize/tools/list/tools/call | `python -m src.mcp_server` |
| 异构模型路由 | `src/router.py` strong/fast/small三档+复杂度修正+成本统计 | `curl /metrics` saved_ratio |
| Reflexion自检 | `src/reflexion.py` 退款前自检,超额自动修正,上限2次转人工 | /chat响应reflections字段 |
| 记忆四层 | working=checkpoint/episodic=摘要表/semantic=偏好/procedural=skills/*.md | `src/memory_layers.build_context()` |
| Context Engineering | 四层记忆结构化组装+分层Prompt(src/prompt.py) | docs/05 |
| 可观测性 | `src/observability.py` trace_id+span落库,/metrics+/traces | `curl /metrics` |
| ReAct/Plan/Reflexion模式 | ReAct=classify→工具;Reflexion=自检节点;Plan-and-Execute/ReWOO/Deep Agents取舍见docs/00 | docs/00 |

测试57个全过(新增15个架构测试),评测12/12。`python -m unittest discover tests`
