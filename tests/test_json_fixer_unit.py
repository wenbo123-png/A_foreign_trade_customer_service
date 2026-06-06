"""
json_fixer 单元测试 —— 测试 4 层 JSON 解析策略和字段补全。
运行方式：python tests/test_json_fixer_unit.py
"""
import sys
import os
import json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.json_fixer import parse_and_validate, _try_parse

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"


def test(fn):
    try:
        fn()
        print(f"  {PASS}  {fn.__doc__ or fn.__name__}")
        return True
    except AssertionError as e:
        print(f"  {FAIL}  {fn.__doc__ or fn.__name__}  —  {e}")
        return False


# ── 第 1 层：直接解析 ──

def test_direct_valid_json():
    """直接解析: 合法 JSON → 成功"""
    raw = json.dumps({"answer": "Yes", "language": "en", "confidence": 0.9,
                      "sources": [], "need_human": False, "lead_fields": {},
                      "follow_up_questions": [], "trace_id": "t1"})
    result = parse_and_validate(raw)
    assert result["answer"] == "Yes"
    assert result["confidence"] == 0.9


# ── 第 2 层：Markdown 代码块提取 ──

def test_markdown_code_block():
    """Markdown 提取: ```json ... ``` → 成功"""
    raw = '```json\n{"answer": "Hi", "language": "en", "confidence": 0.8, "sources": [], "need_human": false, "lead_fields": {}, "follow_up_questions": [], "trace_id": "x"}\n```'
    result = parse_and_validate(raw)
    assert result["answer"] == "Hi"


def test_markdown_code_block_no_lang():
    """Markdown 提取: ``` ... ``` (无 json 标记) → 成功"""
    raw = '```\n{"answer": "Hello", "language": "en", "confidence": 0.7, "sources": [], "need_human": false, "lead_fields": {}, "follow_up_questions": [], "trace_id": "y"}\n```'
    result = parse_and_validate(raw)
    assert result["answer"] == "Hello"


# ── 第 3 层：花括号提取 ──

def test_brace_extraction():
    """花括号提取: 文本中嵌入的 JSON → 成功"""
    raw = 'Some extra text {"answer": "Ok", "language": "en", "confidence": 0.5, "sources": [], "need_human": true, "lead_fields": {}, "follow_up_questions": [], "trace_id": "z"} more text'
    result = parse_and_validate(raw)
    assert result["answer"] == "Ok"


# ── 第 4 层：修复常见错误 ──

def test_repair_trailing_comma():
    """错误修复: 尾部逗号 → 成功"""
    raw = '{"answer": "Yes", "language": "en", "confidence": 0.5, "sources": [], "need_human": false, "lead_fields": {}, "follow_up_questions": [], "trace_id": "tr1",}'
    result = parse_and_validate(raw)
    assert result["answer"] == "Yes"


# ── 字段补齐 ──

def test_missing_fields_get_defaults():
    """字段补齐: 缺字段 → 自动填充默认值"""
    raw = '{"answer": "Hi"}'
    result = parse_and_validate(raw)
    assert "language" in result
    assert "confidence" in result
    assert "sources" in result
    assert "need_human" in result
    assert "lead_fields" in result
    assert "follow_up_questions" in result


# ── confidence 钳制 ──

def test_confidence_clamp_too_high():
    """confidence 钳制: > 1.0 → 1.0"""
    raw = '{"answer": "Hi", "language": "en", "confidence": 999, "sources": [], "need_human": false, "lead_fields": {}, "follow_up_questions": [], "trace_id": "c1"}'
    result = parse_and_validate(raw)
    assert result["confidence"] == 1.0, f"应为 1.0，实际 {result['confidence']}"


def test_confidence_clamp_negative():
    """confidence 钳制: < 0.0 → 0.0"""
    raw = '{"answer": "Hi", "language": "en", "confidence": -99, "sources": [], "need_human": false, "lead_fields": {}, "follow_up_questions": [], "trace_id": "c2"}'
    result = parse_and_validate(raw)
    assert result["confidence"] == 0.0, f"应为 0.0，实际 {result['confidence']}"


def test_confidence_invalid_string():
    """confidence 钳制: 非法字符串 → 0.5"""
    raw = '{"answer": "Hi", "language": "en", "confidence": "high", "sources": [], "need_human": false, "lead_fields": {}, "follow_up_questions": [], "trace_id": "c3"}'
    result = parse_and_validate(raw)
    assert result["confidence"] == 0.5, f"应为 0.5，实际 {result['confidence']}"


# ── 空输入 ──

def test_empty_input_raises():
    """空/空白输入: 抛出 ValueError"""
    try:
        parse_and_validate("")
        assert False, "应抛出 ValueError"
    except ValueError:
        pass

    try:
        parse_and_validate("   ")
        assert False, "应抛出 ValueError"
    except ValueError:
        pass


# ── lead_fields 净化 ──

def test_lead_fields_normalization():
    """lead_fields 净化: 缺字段 → 补 None，多余字段 → 保留可序列化值"""
    raw = '{"answer": "Hi", "language": "en", "confidence": 0.5, "sources": [], "need_human": false, "lead_fields": {"product": "bracket", "quantity": 100}, "follow_up_questions": [], "trace_id": "lf1"}'
    result = parse_and_validate(raw)
    lf = result["lead_fields"]
    assert lf["product"] == "bracket"
    assert lf["quantity"] == 100
    assert lf["country"] is None
    assert lf["material"] is None
    assert lf["drawing_available"] is None


if __name__ == "__main__":
    print("\n  json_fixer 单元测试\n")
    tests = [
        test_direct_valid_json,
        test_markdown_code_block,
        test_markdown_code_block_no_lang,
        test_brace_extraction,
        test_repair_trailing_comma,
        test_missing_fields_get_defaults,
        test_confidence_clamp_too_high,
        test_confidence_clamp_negative,
        test_confidence_invalid_string,
        test_empty_input_raises,
        test_lead_fields_normalization,
    ]
    results = [test(t) for t in tests]
    print(f"\n  {sum(results)}/{len(results)} 通过\n")
    sys.exit(0 if all(results) else 1)
