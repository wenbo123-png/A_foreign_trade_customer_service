"""JSON 解析与修复 —— 4 层降级策略，保证最终总能输出合法 JSON。"""

import json
import re

# 输出协议要求的必须字段
REQUIRED_FIELDS = [
    "answer", "language", "confidence", "sources",
    "need_human", "lead_fields", "follow_up_questions", "trace_id",
]

# 线索字段默认值（全为 null）
LEAD_FIELDS_DEFAULTS = {
    "product": None,
    "quantity": None,
    "country": None,
    "email": None,
    "material": None,
    "drawing_available": None,
}


def parse_and_validate(raw: str, trace_id: str = "") -> dict:
    """解析 LLM 原始输出为标准化 JSON，补齐缺失字段，净化非法值。"""
    parsed = _try_parse(raw)
    if parsed is None:
        raise ValueError("Unable to parse LLM output as JSON")

    # 确保所有必须字段都存在
    _ensure_required_fields(parsed)

    parsed["language"] = parsed.get("language", "en")
    parsed["confidence"] = _clamp_confidence(parsed.get("confidence", 0.5))

    # 过滤掉格式不合法的 sources 条目
    parsed.setdefault("sources", [])
    parsed["sources"] = [
        s for s in parsed["sources"] if isinstance(s, dict) and "id" in s
    ]

    parsed.setdefault("need_human", False)
    parsed.setdefault("follow_up_questions", [])
    parsed["lead_fields"] = _normalize_lead_fields(parsed.get("lead_fields", {}))

    if trace_id:
        parsed["trace_id"] = trace_id

    return parsed


def _try_parse(raw: str) -> dict | None:
    """4 层 JSON 解析策略，逐层降级：

    1. 直接 json.loads
    2. 从 Markdown 代码块提取
    3. 从文本中提取花括号包裹的 JSON
    4. 修复常见错误后再解析
    """
    if not raw or not raw.strip():
        return None

    # 第 1 层：直接解析
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # 第 2 层：从 Markdown 代码块中提取
    code_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", raw, re.DOTALL)
    if code_match:
        try:
            return json.loads(code_match.group(1).strip())
        except json.JSONDecodeError:
            pass

    # 第 3 层：查找花括号包裹的 JSON 结构
    brace_match = re.search(r"\{.*\}", raw, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    # 第 4 层：修复常见格式错误后重试
    try:
        repaired = _repair_common_errors(raw)
        if repaired:
            return json.loads(repaired)
    except json.JSONDecodeError:
        pass

    return None


def _repair_common_errors(raw: str) -> str | None:
    """修复三种常见 JSON 格式错误：

    1. 尾部多余逗号：{"a": 1,} → {"a": 1}
    2. 单引号：{'a': 1} → {"a": 1}
    3. 未加引号的键：{key: "val"} → {"key": "val"}
    """
    text = raw.strip()
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if not brace_match:
        return None
    text = brace_match.group(0)

    # 移除花括号/方括号前的多余逗号
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    # 单引号替换为双引号（仅在整个文本不含双引号时尝试）
    if '"' not in text and "'" in text:
        text = text.replace("'", '"')
    # 给未加引号的 key 加上双引号
    text = re.sub(r'([{,])\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', text)

    return text


def _ensure_required_fields(obj: dict):
    """补齐缺失的必须字段，填默认值。"""
    for field in REQUIRED_FIELDS:
        if field not in obj:
            obj[field] = _default_for_field(field)


def _default_for_field(field: str):
    """各字段的默认值映射。"""
    defaults = {
        "answer": "",
        "language": "en",
        "confidence": 0.3,
        "sources": [],
        "need_human": True,
        "lead_fields": dict(LEAD_FIELDS_DEFAULTS),
        "follow_up_questions": [],
        "trace_id": "",
    }
    return defaults.get(field)


def _normalize_lead_fields(lf: dict) -> dict:
    """净化 lead_fields：确保每个字段类型正确，非法值转为字符串或丢弃。"""
    out = {}
    for key, default in LEAD_FIELDS_DEFAULTS.items():
        val = lf.get(key, default)
        if isinstance(val, bool) or val is None or isinstance(val, str) or isinstance(val, (int, float)):
            out[key] = val
        else:
            out[key] = str(val) if val is not None else None
    return out


def _clamp_confidence(val) -> float:
    """将 confidence 限制在 [0.0, 1.0] 区间内，非法值返回 0.5。"""
    try:
        v = float(val)
        return max(0.0, min(1.0, v))
    except (TypeError, ValueError):
        return 0.5
