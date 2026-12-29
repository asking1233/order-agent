# Reflexion 自检（`src/reflexion.py`）

## 目录

- [为什么做](#为什么做)
- [怎么实现](#怎么实现)
- [如何验证](#如何验证)
- [面试 30 秒话术](#面试-30-秒话术)

## 为什么做

ReAct 是想一步做一步，Reflexion 是做前先自我批判。高风险操作（退款 / 转账）错一次代价大，自检 + 修正重试是 2026 生产 Agent 标配。面试问「怎么保证 Agent 不乱执行」就答这个。

## 怎么实现

| 环节 | 实现 |
| --- | --- |
| 自检清单 | 订单存在 / 金额 ≤ 可退额 / 金额 > 0 / 非重复退款 / 硬上限 |
| 自动修正 | 失败带 `suggestion` 修正重试（如超额 → 改可退额），上限 2 次 |
| 兜底 | 无解 → 转人工，不硬执行 |
| 成本 | 自检走 `small` 模型档（router），代码校验为主、模型为辅 |
| 审计 | `reflections` 全程记录 |
| 数据流 | `agent.node_refund` → `reflexion` → 通过才 `tools.execute_refund` |

## 如何验证

```bash
curl -X POST localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"message": "订单ORD1003退款89元", "thread_id": "t1"}'
# 响应含 reflections 字段

python -m unittest tests.test_architecture2026.TestReflexion
```

## 面试 30 秒话术

> 「退款前加 Reflexion 自检节点：先批判金额是否超可退额、是否重复退，能自动修正的修正重试，修不了转人工，重试有上限防循环。自检用小模型，成本可忽略，全程留痕。」
