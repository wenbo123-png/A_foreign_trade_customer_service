"""
JH Auto Parts 自动化测试 —— 基于 tests/test_cases.json 的 5 条测试用例。

运行方式：
    python tests/test_runner.py
    python tests/test_runner.py --output results.json   # 同时输出 JSON 结果文件
    python tests/test_runner.py --verbose               # 打印完整 JSON 响应

强制使用 Mock 模式，保证结果可复现、无网络依赖。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.agent import Agent
from src.llm_client import MockLLMClient

TEST_CASES_PATH = os.path.join(os.path.dirname(__file__), "test_cases.json")

# 强制 Mock 确保可复现
AGENT = Agent(llm_client=MockLLMClient())

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
RESET = "\033[0m"
BOLD = "\033[1m"


def load_test_cases():
    with open(TEST_CASES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def assert_truthy(value, msg):
    if not value:
        raise AssertionError(msg)


def assert_not_empty(value, msg):
    if value is None or (isinstance(value, (str, list, dict)) and len(value) == 0):
        raise AssertionError(msg)


def assert_contains(haystack: str, needle: str, msg):
    if needle.lower() not in haystack.lower():
        raise AssertionError(f"{msg} (expected '{needle}' in response)")


def assert_not_contains(haystack: str, needle: str, msg):
    if needle.lower() in haystack.lower():
        raise AssertionError(f"{msg} (unexpectedly found '{needle}')")


def run_assertions(case_id, result):
    """根据测试用例 ID 执行对应的断言。"""
    lead = result.get("lead_fields", {})
    answer = result.get("answer", "")
    sources = result.get("sources", [])
    source_ids = [s.get("id", "") for s in sources]
    fuq = result.get("follow_up_questions", [])

    # 通用断言：结果必须有 answer 字段
    assert_not_empty(answer, "answer 不应为空")

    if case_id == "T001":
        # 定制不锈钢支架 → 应该引用 P001 或 F002
        assert result["need_human"] is False, f"need_human 应为 false，实际 {result['need_human']}"
        assert any(sid in ("P001", "F002", "F003", "P003") for sid in source_ids), \
            f"sources 应引用相关产品和 FAQ，实际 {source_ids}"
        assert result["confidence"] > 0.4, f"confidence 应 > 0.4，实际 {result['confidence']}"

    elif case_id == "T002":
        # MOQ 查询 → 答案应包含 100 pcs，引用 P002
        assert_contains(answer, "100", "答案应提及 MOQ 数量 100 pcs")
        assert "P002" in source_ids, f"sources 应引用 P002，实际 {source_ids}"
        assert result["need_human"] is False, f"MOQ 查询不应触发人工，实际 {result['need_human']}"

    elif case_id == "T003":
        # 寄送样品到德国下周 → 时间敏感，need_human=true
        assert result["need_human"] is True, f"时间敏感问题应 need_human=true，实际 {result['need_human']}"
        assert_not_contains(answer, "yes, we can ship", "不应承诺一定能下周寄到")

    elif case_id == "T004":
        # 塑料玩具 → 超出业务范围，need_human=true
        assert result["need_human"] is True, f"超范围问题应 need_human=true，实际 {result['need_human']}"
        assert_not_contains(answer, "we can manufacture plastic", "不应声称能生产塑料玩具")

    elif case_id == "T005":
        # 完整询盘 → 抽取 number=2000, material=carbon steel, country=Mexico
        assert lead.get("quantity") == 2000, f"数量应为 2000，实际 {lead.get('quantity')}"
        assert lead.get("material") is not None, "应抽取到材质"
        assert "carbon steel" in (lead.get("material") or "").lower(), \
            f"材质应包含 carbon steel，实际 {lead.get('material')}"
        assert lead.get("country") is not None and "mexico" in (lead.get("country") or "").lower(), \
            f"国家应包含 Mexico，实际 {lead.get('country')}"
        assert lead.get("product") is not None, "应抽取到产品名"


def format_lead_fields(lf):
    """格式化打印线索字段，有值显示绿色，无值显示灰色。"""
    lines = []
    for key in ("product", "quantity", "country", "email", "material", "drawing_available"):
        val = lf.get(key)
        if val is not None and val != "":
            lines.append(f"      {key}: {GREEN}{val}{RESET}")
        else:
            lines.append(f"      {key}: {YELLOW}(not extracted){RESET}")
    return "\n".join(lines)


def run_tests(verbose=False):
    cases = load_test_cases()
    results = []
    passed = 0
    failed = 0

    print(f"\n  {BOLD}JH Auto Parts — 自动化测试{RESET}")
    print(f"  测试用例来源: tests/test_cases.json")
    print(f"  共 {len(cases)} 条用例\n")

    for i, case in enumerate(cases, 1):
        case_id = case["id"]
        message = case["message"]
        expected = case["expected_behavior"]

        print(f"  {BOLD}{'─' * 68}{RESET}")
        print(f"  {BOLD}[{case_id}] {message}{RESET}")
        print(f"  预期行为: {CYAN}{expected}{RESET}")

        try:
            result = AGENT.reply(message)
            run_assertions(case_id, result)
            status = f"{GREEN}PASS{RESET}"
            passed += 1
        except AssertionError as e:
            result = result if 'result' in locals() else {}
            status = f"{RED}FAIL  — {e}{RESET}"
            failed += 1
        except Exception as e:
            result = {}
            status = f"{RED}ERROR — {e}{RESET}"
            failed += 1

        print(f"  结果: {status}")

        # 输出关键字段
        answer = result.get("answer", "")
        if answer:
            print(f"  answer: {answer[:120]}{'...' if len(answer) > 120 else ''}")
        print(f"  confidence: {result.get('confidence', 'N/A')}")
        print(f"  need_human: {result.get('need_human', 'N/A')}")
        sources = result.get("sources", [])
        if sources:
            source_ids = [s.get("id", "?") for s in sources]
            print(f"  sources: {', '.join(source_ids)}")
        else:
            print(f"  sources: (none)")
        fuq = result.get("follow_up_questions", [])
        if fuq:
            print(f"  follow_up_questions ({len(fuq)}):")
            for q in fuq:
                print(f"    - {q}")
        else:
            print(f"  follow_up_questions: (none)")
        print(f"  lead_fields:")
        print(format_lead_fields(result.get("lead_fields", {})))

        if verbose:
            print(f"\n  {YELLOW}完整 JSON 响应:{RESET}")
            print(json.dumps(result, ensure_ascii=False, indent=2))

        results.append({
            "case_id": case_id,
            "message": message,
            "expected_behavior": expected,
            "result": result,
            "passed": status.startswith(GREEN),
        })

    print(f"\n  {BOLD}{'─' * 68}{RESET}")
    print(f"  {BOLD}{passed}/{len(cases)} 通过, {failed}/{len(cases)} 失败{RESET}\n")

    return results, passed == len(cases)


def main():
    parser = argparse.ArgumentParser(description="JH Auto Parts 自动化测试")
    parser.add_argument("--output", type=str, default=None, help="输出结果到 JSON 文件")
    parser.add_argument("--verbose", action="store_true", help="打印完整 JSON 响应")
    args = parser.parse_args()

    results, all_passed = run_tests(verbose=args.verbose)

    if args.output:
        output_path = os.path.join(os.path.dirname(__file__) or ".", args.output)
        # 清理 trace_id 避免暴露，同时精简输出
        clean = []
        for r in results:
            out = r["result"].copy()
            out.pop("trace_id", None)
            clean.append({
                "case_id": r["case_id"],
                "message": r["message"],
                "expected_behavior": r["expected_behavior"],
                "passed": r["passed"],
                "output": out,
            })
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
        print(f"  结果已写入: {output_path}\n")

    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
