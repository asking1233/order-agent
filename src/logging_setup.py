import json, logging, sys, time
class JsonFormatter(logging.Formatter):
    def format(self, r):
        d = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(r.created)),
             "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        for k in ("request_id", "thread_id", "path", "status", "duration_ms"):
            if hasattr(r, k): d[k] = getattr(r, k)
        if r.exc_info: d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d, ensure_ascii=False)
def setup_logging(level="INFO"):
    h = logging.StreamHandler(sys.stdout); h.setFormatter(JsonFormatter())
    root = logging.getLogger(); root.handlers = [h]; root.setLevel(level)
    return logging.getLogger("order-agent")
