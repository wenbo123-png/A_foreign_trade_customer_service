"""
session 多轮对话单元测试 —— 测试线索累积、追问递减、高价值评分变化。
运行方式：python tests/test_session_unit.py
"""
import sys
import os
import json
import tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


# ── 线索累积 ──

def test_two_round_accumulation():
    """两轮线索累积: 第1轮的产品+材质保留到第2轮"""
    agent = Agent(llm_client=MockLLMClient())
    sid = "acc-001"

    # 第1轮：只提供产品和材质
    r1 = agent.reply("I need carbon steel brackets", session_id=sid)
    lf1 = r1["lead_fields"]
    assert lf1["product"] is not None, "第1轮应抽取产品"
    assert lf1["material"] is not None, "第1轮应抽取材质"
    assert lf1["quantity"] is None, "第1轮无数量"
    assert lf1["country"] is None, "第1轮无国家"

    # 第2轮：补充数量和目的国
    r2 = agent.reply("2000 pieces, ship to Germany", session_id=sid)
    lf2 = r2["lead_fields"]
    assert lf2["product"] is not None, "第2轮应保留产品"
    assert lf2["material"] is not None, "第2轮应保留材质"
    assert lf2["quantity"] == 2000, f"第2轮数量应为2000，实际 {lf2['quantity']}"
    assert lf2["country"] is not None and "germany" in lf2["country"].lower(), \
        f"第2轮国家应含 Germany，实际 {lf2['country']}"


# ── 追问递减 ──

def test_follow_up_decreases():
    """追问递减: 线索越多，追问越少"""
    agent = Agent(llm_client=MockLLMClient())
    sid = "fu-001"

    r1 = agent.reply("I need some parts", session_id=sid)
    n1 = len(r1["follow_up_questions"])

    r2 = agent.reply("carbon steel, 500 pcs, shipped to Canada, here's my drawing", session_id=sid)
    n2 = len(r2["follow_up_questions"])

    assert n2 <= n1, f"第2轮追问应 ≤ 第1轮（{n1} → {n2}）"


# ── Session 隔离 ──

def test_session_isolation():
    """Session 隔离: 不同的 session_id 互不影响"""
    agent = Agent(llm_client=MockLLMClient())

    agent.reply("I need carbon steel brackets", session_id="sid-A")
    agent.reply("I need aluminum parts", session_id="sid-B")

    # session A 有 bracket+steel，再问一次确认
    ra = agent.reply("shipped to Mexico", session_id="sid-A")
    assert ra["lead_fields"]["product"] is not None, "session A 应保留产品"
    assert "steel" in (ra["lead_fields"]["material"] or "").lower(), "session A 应保留 steel"

    # session B 有 aluminum parts
    rb = agent.reply("shipped to Germany", session_id="sid-B")
    assert "aluminum" in (rb["lead_fields"]["material"] or "").lower(), "session B 应保留 aluminum"


# ── 高价值评分随轮次变化 ──

def test_lead_score_increases():
    """高价值评分递增: 填的字段越多，评分越高"""
    agent = Agent(llm_client=MockLLMClient())
    sid = "score-001"

    r1 = agent.reply("I need carbon steel brackets", session_id=sid)
    s1 = r1.get("lead_score", 0)

    r2 = agent.reply("2000 units, shipped to Mexico, I have drawings", session_id=sid)
    s2 = r2.get("lead_score", 0)

    assert s2 > s1, f"第2轮评分({s2})应 > 第1轮({s1})"
    assert s2 >= 70, f"完整询盘应达到高价值阈值，实际 {s2}"


# ── 高价值询盘文件持久化 ──

def test_lead_saved_to_file():
    """询盘持久化: 高分询盘写入 leads.json（格式化 JSON 数组）"""
    import src.agent as agent_module
    saved = agent_module._LEADS_FILE
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            leads_file = Path(tmpdir) / "leads.json"
            agent = Agent(llm_client=MockLLMClient())
            agent_module._LEADS_FILE = leads_file

            agent.reply(
                "I need 2000 carbon steel brackets, shipped to Mexico, here is my STEP file. "
                "My email is buyer@test.com",
                session_id="s1",
            )
            assert leads_file.exists(), "高价值询盘应写入 leads.json"

            with open(leads_file, "r", encoding="utf-8") as f:
                saved_data = json.load(f)
            assert isinstance(saved_data, list), "文件应是 JSON 数组"
            assert len(saved_data) == 1, f"应有 1 条记录，实际 {len(saved_data)}"
            assert saved_data[0]["score"] >= 70, f"分数应 >= 70，实际 {saved_data[0]['score']}"
            lead = saved_data[0]["lead_fields"]
            assert lead["quantity"] == 2000
            assert lead["material"] is not None
            assert lead["country"] is not None
            assert lead["drawing_available"] is True
            assert lead["email"] is not None
            # 验证内存与文件同步
            assert len(agent.leads) == 1
    finally:
        agent_module._LEADS_FILE = saved


def test_low_score_not_saved():
    """询盘持久化: 低分询盘不写入文件"""
    import src.agent as agent_module
    saved = agent_module._LEADS_FILE
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            leads_file = Path(tmpdir) / "leads.json"
            agent = Agent(llm_client=MockLLMClient())
            agent_module._LEADS_FILE = leads_file

            agent.reply("What is MOQ?", session_id="s2")
            assert not leads_file.exists(), "低分询盘不应创建 leads.json"
            assert len(agent.leads) == 0, "低分询盘不应写入 self.leads"
    finally:
        agent_module._LEADS_FILE = saved


def test_multiple_leads_append():
    """询盘持久化: 多条高分询盘追加，格式化 JSON 数组"""
    import src.agent as agent_module
    saved = agent_module._LEADS_FILE
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            leads_file = Path(tmpdir) / "leads.json"
            agent = Agent(llm_client=MockLLMClient())
            agent_module._LEADS_FILE = leads_file

            agent.reply(
                "I need 2000 pcs carbon steel brackets, shipped to Mexico",
                session_id="s1",
            )
            agent.reply(
                "I need 3000 pcs aluminum parts, shipped to Germany, I have STEP files, email me@test.com",
                session_id="s2",
            )

            with open(leads_file, "r", encoding="utf-8") as f:
                saved_data = json.load(f)
            assert isinstance(saved_data, list), "文件应是 JSON 数组"
            assert len(saved_data) == 2, f"应有 2 条记录，实际 {len(saved_data)}"
            assert saved_data[0]["session_id"] == "s1"
            assert saved_data[1]["session_id"] == "s2"
            assert len(agent.leads) == 2, "self.leads 应与文件同步"
    finally:
        agent_module._LEADS_FILE = saved


if __name__ == "__main__":
    print("\n  session 多轮对话单元测试\n")
    tests = [
        test_two_round_accumulation,
        test_follow_up_decreases,
        test_session_isolation,
        test_lead_score_increases,
        test_lead_saved_to_file,
        test_low_score_not_saved,
        test_multiple_leads_append,
    ]
    results = [test(t) for t in tests]
    print(f"\n  {sum(results)}/{len(results)} 通过\n")
    sys.exit(0 if all(results) else 1)
