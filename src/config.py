import os
# 动态读取env:测试可注入临时路径,避免import顺序导致共享默认库
def __getattr__(name):
    if name == "DB_PATH": return os.getenv("DB_PATH", "data/orders.db")
    if name == "CHECKPOINT_PATH": return os.getenv("CHECKPOINT_PATH", "data/checkpoints.db")
    if name == "REFUND_APPROVAL_THRESHOLD": return float(os.getenv("REFUND_APPROVAL_THRESHOLD", "500"))
    if name == "LOG_LEVEL": return os.getenv("LOG_LEVEL", "INFO")
    raise AttributeError(name)
