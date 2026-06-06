"""
error_codes 单元测试 —— 测试错误码枚举和 Agent 错误响应结构。
运行方式：python tests/test_error_codes_unit.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.error_codes import ErrorCode, ERROR_MESSAGES
from src.agent import Agent
from src.llm_client import MockLLMClient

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


# ── 错误码枚举值 ──

def test_error_code_values():
    """错误码值：E001-E005 格式正确"""
    assert ErrorCode.EMPTY_INPUT == "E001"
    assert ErrorCode.INVALID_REQUEST == "E002"
    assert ErrorCode.LLM_FAILED == "E003"
    assert ErrorCode.PARSE_FAILED == "E004"
    assert ErrorCode.INTERNAL_ERROR == "E005"


def test_error_code_is_string():
    """错误码类型：继承 str，可直接 JSON 序列化"""
    import json
    encoded = json.dumps({"code": ErrorCode.EMPTY_INPUT})
    assert '"E001"' in encoded


def test_error_messages_all_codes():
    """错误描述：每个 ErrorCode 都有对应的消息"""
    for code in ErrorCode:
        assert code in ERROR_MESSAGES, f"{code} 缺少描述"
        assert len(ERROR_MESSAGES[code]) > 0, f"{code} 描述为空"


# ── 空输入错误响应 ──

def test_empty_input_has_error_code():
    """空输入响应: error_code=E001, error_detail 存在"""
    agent = Agent(llm_client=MockLLMClient())
    r = agent.reply("")
    assert r["error_code"] == "E001", f"应为 E001，实际 {r['error_code']}"
    assert r["confidence"] == 0.0
    assert r["need_human"] is False


# ── 正常响应不含错误码 ──

def test_normal_response_error_code_none():
    """正常响应: error_code=None, error_detail=None"""
    agent = Agent(llm_client=MockLLMClient())
    r = agent.reply("Can you make stainless steel brackets?")
    assert r["error_code"] is None, f"正常响应 error_code 应为 None，实际 {r['error_code']}"
    assert r["error_detail"] is None, f"正常响应 error_detail 应为 None，实际 {r['error_detail']}"
    assert len(r["answer"]) > 0


# ── 错误码是字符串可被程序化判断 ──

def test_error_code_programmatic_check():
    """错误码可用性: 调用方可用 == 判断错误类型"""
    agent = Agent(llm_client=MockLLMClient())
    r = agent.reply("")
    # 调用方可按以下方式判断
    if r["error_code"] == "E001":
        is_empty = True
    else:
        is_empty = False
    assert is_empty is True


if __name__ == "__main__":
    print("\n  error_codes 单元测试\n")
    tests = [
        test_error_code_values,
        test_error_code_is_string,
        test_error_messages_all_codes,
        test_empty_input_has_error_code,
        test_normal_response_error_code_none,
        test_error_code_programmatic_check,
    ]
    results = [test(t) for t in tests]
    print(f"\n  {sum(results)}/{len(results)} 通过\n")
    sys.exit(0 if all(results) else 1)
