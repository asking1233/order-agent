# Reflexion自检(src/reflexion.py)
## 为什么做
ReAct是想一步做一步,Reflexion是做前先自我批判。高风险操作(退款/转账)错一次代价大,
自检+修正重试是2026生产Agent标配,面试问"怎么保证Agent不乱执行"就答这个。
## 怎么实现
- 退款节点执行前reflect_and_fix:自检清单(订单存在/金额≤可退额/>0/非重复/硬上限)
- 失败带suggestion自动修正(如超额→改可退额)重试,上限2次;无解→转人工,不硬执行
- 自检走small模型档(router),代码校验为主、模型为辅;reflections全程记录可审计
- 数据流:agent.node_refund → reflexion → 通过才tools.execute_refund
## 如何验证
```bash
curl -X POST localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"message":"订单ORD1003退款89元","thread_id":"t1"}'   # 响应含reflections
python -m unittest tests.test_architecture2026.TestReflexion
```
## 面试30秒话术
"退款前加Reflexion自检节点:先批判金额是否超可退额、是否重复退,能自动修正的修正重试,
修不了转人工,重试有上限防循环。自检用小模型,成本可忽略,全程留痕。"
