"""工具权限分级(面试考点:安全与权限)。
READ只读自动放行;WRITE写操作限额内放行;CRITICAL大额必须人工审批。
角色:customer(终端用户经Agent)/agent(自动执行)/admin(审批人)。"""
from enum import Enum
from . import config

class Level(Enum):
    READ = "read"; WRITE = "write"; CRITICAL = "critical"

TOOL_LEVELS = {"query_order": Level.READ, "query_logistics": Level.READ,
               "execute_refund": Level.WRITE}
# 单笔硬上限:超过直接拒绝,不进审批(防模型被诱导大额转账)
HARD_LIMIT = 10000.0

def check(tool: str, amount: float = 0, role: str = "agent") -> str:
    """返回 allow / approval / deny。权限判断在代码侧,不信任模型输出。"""
    level = TOOL_LEVELS.get(tool)
    if level is None: return "deny"          # 未注册工具默认拒绝(白名单)
    if level == Level.READ: return "allow"
    if amount > HARD_LIMIT: return "deny"
    if amount > config.REFUND_APPROVAL_THRESHOLD and role != "admin":
        return "approval"
    return "allow"
