"""
测试项目要求中的 6 种必须处理的边界场景。

运行方式：
    python tests/test_scenarios.py

场景列表：
    1. 知识库有明确答案 → 正常回答并引用来源
    2. 知识库没有相关信息 → need_human=true，不编造
    3. 访客问题太模糊 → 回答中要求补充信息
    4. 访客给了询盘线索 → 抽取产品、数量、国家、材料
    5. LLM 返回非法 JSON → 解析/修复/重试/降级，不能崩溃
    6. 输入为空 → 返回明确错误，不崩溃
"""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.agent import Agent
from src.llm_client import MockLLMClient, LLMClient

# 强制使用 Mock 模式，保证测试结果可复现、无网络依赖
_MOCK = MockLLMClient()


PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"


def run_test(name, fn):
    try:
        fn()
        print(f"  {PASS}  {name}")
        return True
    except AssertionError as e:
        print(f"  {FAIL}  {name}  —  {e}")
        return False
    except Exception as e:
        print(f"  {FAIL}  {name}  —  unexpected error: {e}")
        return False


# ==================== 场景 5 辅助：注入故意返回坏 JSON 的 LLM 客户端 ====================

class FaultyLLMClient(LLMClient):
    """首次返回非法文本，重试时返回合法 JSON，用于测试 JSON 修复/重试链路。"""

    def __init__(self):
        self.calls = 0

    def generate(self, system_prompt: str, user_message: str) -> str:
        self.calls += 1
        if self.calls == 1:
            # 第一次：返回完全不是 JSON 的文本
            return "this is not json at all"
        else:
            # 重试时：返回合法 JSON
            return json.dumps({
                "answer": "Fallback successful",
                "language": "en",
                "confidence": 0.5,
                "sources": [],
                "need_human": True,
                "lead_fields": {},
                "follow_up_questions": [],
                "trace_id": "",
            }, ensure_ascii=False)


# ==================== 6 个场景测试 ====================

def test_scenario_1_clear_answer():
    """场景 1：知识库有明确答案 —— 回答非空，有来源引用，无需人工跟进。"""
    agent = Agent(llm_client=_MOCK)
    result = agent.reply("Can you make custom stainless steel brackets based on my drawing?")

    assert result["answer"], "answer 不应为空"
    assert isinstance(result["sources"], list) and len(result["sources"]) > 0, \
        "sources 应至少包含一条引用"
    assert result["need_human"] is False, f"need_human 应为 false，实际为 {result['need_human']}"
    assert any(s["id"] in ("P001", "P003", "F002") for s in result["sources"]), \
        "sources 应引用 P001（支架产品）或 F002（OEM 支持）"
    assert result["confidence"] > 0.5, f"confidence 应偏高，实际为 {result['confidence']}"


def test_scenario_2_no_relevant_info():
    """场景 2：知识库无相关信息 —— need_human=true，不编造答案。"""
    agent = Agent(llm_client=_MOCK)
    result = agent.reply("Do you produce electronic components for consumer devices?")

    assert result["need_human"] is True, \
        f"超范围问题应 need_human=true，实际为 {result['need_human']}"

    # 回答不应声称能做电子产品
    answer_low = result["answer"].lower()
    assert "yes, we can" not in answer_low and "we manufacture" not in answer_low, \
        f"不应声称能生产电子产品，实际回答: {result['answer'][:80]}"


def test_scenario_3_vague_question():
    """场景 3：问题太模糊 —— follow_up_questions 至少包含一条追问。"""
    agent = Agent(llm_client=_MOCK)
    result = agent.reply("I need some parts.")

    assert isinstance(result["follow_up_questions"], list), \
        "follow_up_questions 应为列表"
    assert len(result["follow_up_questions"]) >= 1, \
        "应至少有一条追问，引导访客补充具体信息"


def test_scenario_4_lead_extraction():
    """场景 4：访客给了询盘线索 —— 正确抽取产品、数量、国家、材料。"""
    agent = Agent(llm_client=_MOCK)
    result = agent.reply(
        "I need 2000 carbon steel brackets, powder coated, shipped to Mexico. "
        "What do you need for quotation?"
    )

    lead = result["lead_fields"]
    assert lead["product"] is not None, "应抽取到产品名"
    assert lead["quantity"] == 2000, f"数量应为 2000，实际为 {lead['quantity']}"
    assert lead["country"] and "mexico" in lead["country"].lower(), \
        f"国家应包含 Mexico，实际为 {lead['country']}"
    assert lead["material"] is not None and "carbon steel" in lead["material"].lower(), \
        f"材质应包含 carbon steel，实际为 {lead['material']}"


def test_scenario_5_invalid_json():
    """场景 5：LLM 返回非法 JSON —— 自动重试，不崩溃，最终返回合法结果。"""
    faulty_llm = FaultyLLMClient()
    agent = Agent(llm_client=faulty_llm)

    result = agent.reply("Can you make custom stainless steel brackets?")

    assert result is not None, "不应崩溃，应返回字典"
    assert "answer" in result, "结果中必须包含 answer 字段"
    # 预期调用 2 次：第 1 次返回坏 JSON 触发重试，第 2 次成功
    assert faulty_llm.calls == 2, f"预期 2 次调用（失败 + 重试），实际 {faulty_llm.calls} 次"
    assert result["answer"] is not None and len(result["answer"]) > 0, \
        "降级后应能生成有效的回答"


def test_scenario_6_empty_input():
    """场景 6：输入为空 —— 返回明确错误信息，不崩溃。"""
    agent = Agent(llm_client=_MOCK)
    result = agent.reply("")

    assert result is not None, "空输入不应崩溃"
    assert "empty" in result["answer"].lower(), \
        f"错误信息应提及 empty/missing，实际为: {result['answer'][:60]}"
    assert result["confidence"] == 0.0


# ==================== 主入口 ====================

def main():
    print("\n  测试 6 种必须处理的边界场景\n")

    tests = [
        ("1. 知识库有明确答案 → 正常引用", test_scenario_1_clear_answer),
        ("2. 知识库无相关信息 → need_human", test_scenario_2_no_relevant_info),
        ("3. 问题模糊 → 要求补充", test_scenario_3_vague_question),
        ("4. 有询盘线索 → 抽取字段", test_scenario_4_lead_extraction),
        ("5. 非法 JSON → 修复/降级", test_scenario_5_invalid_json),
        ("6. 输入为空 → 错误响应", test_scenario_6_empty_input),
    ]

    results = [run_test(name, fn) for name, fn in tests]

    passed = sum(results)
    print(f"\n  {passed}/{len(results)} 通过\n")

    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
