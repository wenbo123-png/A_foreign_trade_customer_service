"""全链路日志 —— JSONL 格式写入 logs/app.log，每次请求记录一条完整追踪。"""

import logging
import json
import os
from datetime import datetime, timezone
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_FILE = LOG_DIR / "app.log"

_trace_logger = None


def _ensure_log_dir():
    """确保日志目录存在。"""
    os.makedirs(LOG_DIR, exist_ok=True)


def get_trace_logger():
    """获取（懒初始化）单例 trace logger，FileHandler 只添加一次。"""
    global _trace_logger
    if _trace_logger is not None:
        return _trace_logger

    _ensure_log_dir()

    _trace_logger = logging.getLogger("trace")
    _trace_logger.setLevel(logging.INFO)
    _trace_logger.propagate = False  # 不向 root logger 传播，避免重复输出

    if not _trace_logger.handlers:
        handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        handler.setLevel(logging.INFO)
        _trace_logger.addHandler(handler)

    return _trace_logger


def log_trace(
    trace_id: str,
    raw_input: dict | None = None,
    retrieved_docs: list | None = None,
    llm_raw_output: str | None = None,
    final_output: dict | None = None,
    error: str | None = None,
    fallback_triggered: bool = False,
):
    """记录一次完整的请求追踪日志。

    必填：trace_id + timestamp。
    可选字段仅在有值时写入，避免空字段膨胀日志。
    """
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trace_id": trace_id,
    }
    if raw_input is not None:
        entry["raw_input"] = raw_input
    if retrieved_docs is not None:
        entry["retrieved_docs"] = [
            {"id": d["id"], "text": d["text"], "score": round(s, 4)}
            for d, s in retrieved_docs
        ]
    if llm_raw_output is not None:
        entry["llm_raw_output"] = llm_raw_output
    if final_output is not None:
        entry["final_output"] = final_output
    if error is not None:
        entry["error"] = error
    if fallback_triggered:
        entry["fallback_triggered"] = True

    logger = get_trace_logger()
    logger.info(json.dumps(entry, ensure_ascii=False))
