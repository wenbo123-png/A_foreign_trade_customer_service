"""
lead_extractor 单元测试 —— 测试每个抽取函数的独立行为。
运行方式：python tests/test_lead_extractor_unit.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lead_extractor import (
    extract_lead_fields,
    merge_lead_fields,
    score_lead,
    generate_follow_up_questions,
)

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


# ── extract_lead_fields 测试 ──

def test_extract_quantity_with_pcs():
    """数量提取: "2000 pcs" → 2000"""
    result = extract_lead_fields("I need 2000 pcs carbon steel brackets")
    assert result["quantity"] == 2000, f"应为 2000，实际 {result['quantity']}"


def test_extract_quantity_with_k():
    """数量提取: "3k pieces" → 3000"""
    result = extract_lead_fields("Need 3k pieces of aluminum parts")
    assert result["quantity"] == 3000, f"应为 3000，实际 {result['quantity']}"


def test_extract_quantity_need_format():
    """数量提取: "need 500 brackets" → 500"""
    result = extract_lead_fields("I need 500 brackets for my project")
    assert result["quantity"] == 500, f"应为 500，实际 {result['quantity']}"


def test_extract_quantity_none():
    """数量提取: 无数量信息 → None"""
    result = extract_lead_fields("Can you make custom parts?")
    assert result["quantity"] is None, f"应为 None，实际 {result['quantity']}"


def test_extract_material_single():
    """材质提取: "stainless steel" → 命中"""
    result = extract_lead_fields("I want stainless steel brackets")
    assert "stainless steel" in (result["material"] or ""), \
        f"应包含 stainless steel，实际 {result['material']}"


def test_extract_material_multiple():
    """材质提取: 多个材质 → 逗号分隔"""
    result = extract_lead_fields("carbon steel, powder coated brackets")
    assert result["material"] is not None
    assert "carbon steel" in result["material"]
    assert "powder coated" in result["material"]


def test_extract_material_none():
    """材质提取: 无材质关键词 → None"""
    result = extract_lead_fields("What is your MOQ?")
    assert result["material"] is None, f"应为 None，实际 {result['material']}"


def test_extract_country():
    """国家提取: "shipped to Mexico" → Mexico"""
    result = extract_lead_fields("Ship 100 pcs to Mexico please")
    assert result["country"] and "mexico" in result["country"].lower(), \
        f"应包含 Mexico，实际 {result['country']}"


def test_extract_country_from_visitor():
    """国家提取: 优先使用 visitor.country"""
    result = extract_lead_fields("Need brackets", visitor={"country": "Germany"})
    assert result["country"] and "germany" in result["country"].lower(), \
        f"应为 Germany，实际 {result['country']}"


def test_extract_drawing_available():
    """图纸提取: "based on my drawing" → True"""
    result = extract_lead_fields("Can you make parts based on my drawing?")
    assert result["drawing_available"] is True, \
        f"应为 True，实际 {result['drawing_available']}"


def test_extract_drawing_not_available():
    """图纸提取: 无图纸关键词 → None"""
    result = extract_lead_fields("What is the MOQ?")
    assert result["drawing_available"] is None, \
        f"应为 None，实际 {result['drawing_available']}"


# ── merge_lead_fields 测试 ──

def test_merge_new_fills_old_none():
    """线索合并: 新值填充旧值的 None"""
    old = {"product": None, "quantity": None, "country": None,
           "email": None, "material": None, "drawing_available": None}
    new = {"product": "bracket", "quantity": 500, "country": "Mexico",
           "email": None, "material": "steel", "drawing_available": None}
    merged = merge_lead_fields(old, new)
    assert merged["product"] == "bracket"
    assert merged["quantity"] == 500
    assert merged["country"] == "Mexico"
    assert merged["material"] == "steel"


def test_merge_new_overwrites_old():
    """线索合并: 新值非空时覆盖旧值（切换产品场景）"""
    old = {"product": "bracket", "quantity": 2000, "country": "Mexico",
           "email": None, "material": "carbon steel", "drawing_available": None}
    new = {"product": "CNC machined aluminum part", "quantity": None, "country": None,
           "email": None, "material": "aluminum", "drawing_available": None}
    merged = merge_lead_fields(old, new)
    assert merged["product"] == "CNC machined aluminum part", "新产品应覆盖旧产品"
    assert merged["material"] == "aluminum", "新材质应覆盖旧材质"
    assert merged["quantity"] == 2000, "新值为 None 时保留旧数量"
    assert merged["country"] == "Mexico", "新值为 None 时保留旧国家"


# ── score_lead 测试 ──

def test_score_high_value():
    """线索评分: 完整询盘 → >= 70 (高价值)"""
    lead = {"product": "bracket", "quantity": 2000, "country": "Mexico",
            "email": "buyer@test.com", "material": "carbon steel", "drawing_available": True}
    s = score_lead(lead)
    assert s >= 70, f"完整询盘应 >= 70，实际 {s}"


def test_score_low_value_empty():
    """线索评分: 空线索 → 0"""
    lead = {"product": None, "quantity": None, "country": None,
            "email": None, "material": None, "drawing_available": None}
    s = score_lead(lead)
    assert s == 0, f"空线索应为 0，实际 {s}"


def test_score_boundary_quantity():
    """线索评分: quantity=500 → 25 (不是 40)"""
    lead = {"product": "part", "quantity": 500, "country": None,
            "email": None, "material": None, "drawing_available": None}
    s = score_lead(lead)
    assert s == 35, f"product(10) + quantity(25) = 35，实际 {s}"


# ── generate_follow_up_questions 测试 ──

def test_follow_up_all_empty():
    """追问生成: 全空 → 4 条追问（最多 4 条）"""
    lead = {"product": None, "quantity": None, "country": None,
            "email": None, "material": None, "drawing_available": None}
    qs = generate_follow_up_questions(lead)
    assert len(qs) == 4, f"全空应为 4 条，实际 {len(qs)}"


def test_follow_up_all_filled():
    """追问生成: 全填 → 0 条追问"""
    lead = {"product": "bracket", "quantity": 2000, "country": "Germany",
            "email": "a@b.com", "material": "steel", "drawing_available": True}
    qs = generate_follow_up_questions(lead)
    assert len(qs) == 0, f"全填应为 0 条，实际 {len(qs)}"


if __name__ == "__main__":
    print("\n  lead_extractor 单元测试\n")
    tests = [
        test_extract_quantity_with_pcs,
        test_extract_quantity_with_k,
        test_extract_quantity_need_format,
        test_extract_quantity_none,
        test_extract_material_single,
        test_extract_material_multiple,
        test_extract_material_none,
        test_extract_country,
        test_extract_country_from_visitor,
        test_extract_drawing_available,
        test_extract_drawing_not_available,
        test_merge_new_fills_old_none,
        test_merge_new_overwrites_old,
        test_score_high_value,
        test_score_low_value_empty,
        test_score_boundary_quantity,
        test_follow_up_all_empty,
        test_follow_up_all_filled,
    ]
    results = [test(t) for t in tests]
    print(f"\n  {sum(results)}/{len(results)} 通过\n")
    sys.exit(0 if all(results) else 1)
