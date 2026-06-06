"""客户线索抽取 —— 基于正则和关键词，从访客消息中提取产品、材质、数量、国家等信息。"""

import re

# 材质关键词（英文）
MATERIAL_KEYWORDS = [
    "stainless steel", "carbon steel", "aluminum", "aluminium",
    "6061 aluminum", "7075 aluminum", "steel", "brass", "copper",
    "titanium", "plastic", "nylon", "powder coated", "galvanized",
]
# 国家/地区名称（英文小写）
COUNTRY_NAMES = [
    "germany", "france", "italy", "spain", "uk", "united kingdom",
    "united states", "usa", "canada", "mexico", "brazil", "australia",
    "japan", "korea", "vietnam", "thailand", "netherlands", "poland",
    "sweden", "norway", "finland", "denmark", "belgium", "singapore",
    "malaysia", "indonesia", "india", "china", "dubai", "uae",
]
# 图纸/设计文件关键词（注意：sample 指实物样品，不纳入图纸关键词）
DRAWING_KEYWORDS = [
    "drawing", "step", "dxf", "3d model", "cad",
    "stp", "iges", "igs", "pdf", "blueprint", "图纸",
]
# 产品关键词 —— 按长度降序，用户说了什么就提取什么
PRODUCT_KEYWORDS = [
    "support frame", "aluminum part", "metal part", "auto part",
    "stamping", "bracket", "automotive", "cnc",
    "toy", "part", "component", "product",
]


def extract_lead_fields(
    message: str,
    visitor: dict | None = None,
    matched_docs: list[dict] | None = None,
) -> dict:
    """从访客消息中抽取所有线索字段，返回标准化字典。"""
    message_lower = message.lower() if message else ""
    visitor = visitor or {}
    matched_docs = matched_docs or []

    product = _extract_product(message_lower, matched_docs)
    material = _extract_material(message_lower)
    quantity = _extract_quantity(message_lower)
    country = visitor.get("country") or _extract_country(message_lower) or None
    email = visitor.get("email") or _extract_email(message_lower) or None
    drawing_available = _extract_drawing(message_lower)

    return {
        "product": product,
        "quantity": quantity,
        "country": country,
        "email": email,
        "material": material,
        "drawing_available": drawing_available,
    }


def _extract_product(message_lower: str, matched_docs: list[dict]) -> str | None:
    """产品提取：优先匹配用户消息中的产品关键词（反映用户实际表述），
    关键词匹配不到时再从 KB 产品文档中推断，都匹配不到返回 None。"""
    # 第一优先：从用户消息中匹配产品关键词（最长匹配优先，更具体）
    best_kw = None
    for kw in sorted(PRODUCT_KEYWORDS, key=len, reverse=True):
        if kw in message_lower:
            best_kw = kw
            break  # 已按长度降序，第一个匹配即最长
    if best_kw:
        return best_kw

    # 第二优先：从检索到的产品文档中推测产品名
    prod_docs = [d for d in matched_docs if d.get("type") == "product"]
    if prod_docs:
        query_words = set(message_lower.split())
        scored = []
        for d in prod_docs:
            text = d.get("text", "")
            prod_name = text.split(" Materials")[0] if " Materials" in text else text[:60]
            name_words = set(prod_name.lower().split())
            hit_count = len(query_words & name_words)
            text_overlap = len(query_words & set(text.lower().split()))
            scored.append((hit_count, text_overlap, d))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)

        best = scored[0][2]
        text = best.get("text", "")
        return text.split(" Materials")[0] if " Materials" in text else text[:60]

    return None


def _extract_material(message_lower: str) -> str | None:
    """材质提取：从 MATERIAL_KEYWORDS 中匹配，支持多个材质同时命中。
    匹配后过滤掉已被更长关键词包含的子串（如 "steel" 被 "stainless steel" 包含）。"""
    found = []
    for kw in sorted(MATERIAL_KEYWORDS, key=len, reverse=True):
        if kw in message_lower:
            found.append(kw)
    # 去重：移除是其他已匹配关键词子串的短词
    filtered = []
    for f in found:
        if not any(f != other and f in other for other in found):
            filtered.append(f)
    return ", ".join(filtered) if filtered else None


def _extract_quantity(message_lower: str) -> int | None:
    """数量提取：支持多种常见英文数量表达。

    覆盖格式：2000 pcs/pieces/units、3k/thousand、quantity: 500、need 2000 等。
    k/thousand 会自动乘以 1000。
    """
    patterns = [
        r"(\d+)\s*(?:pcs|pieces?|units?|sets?|samples?)",
        r"(\d+)\s*(?:k|thousand)",
        r"quantity[:\s]*(\d+)",
        r"(?:need|want|require|for)\s+(\d+)\s",
        r"(\d+)\s+pc",
    ]
    for pat in patterns:
        m = re.search(pat, message_lower)
        if m:
            val = int(m.group(1))
            if m.group(0).endswith(("k", "thousand")):
                val *= 1000
            return val
    return None


def _extract_country(message_lower: str) -> str | None:
    """国家提取：从 COUNTRY_NAMES 列表中匹配，返回首字母大写格式。"""
    for country in COUNTRY_NAMES:
        if country in message_lower:
            return country.title()
    return None


def _extract_drawing(message_lower: str) -> bool | None:
    """图纸提取：命中绘图/设计文件关键词返回 True，否则 None。"""
    for kw in DRAWING_KEYWORDS:
        if kw in message_lower:
            return True
    return None


def _extract_email(message_lower: str) -> str | None:
    """邮箱提取：从消息文本中匹配标准邮箱格式，只取第一个命中。"""
    m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", message_lower)
    return m.group(0) if m else None


def generate_follow_up_questions(lead_fields: dict) -> list[str]:
    """根据已抽取线索的缺失字段生成追问列表，最多 4 条。

    逻辑：哪个字段缺就问哪个，优先级为 product → drawing → quantity → material → country → email。
    """
    questions = []
    if not lead_fields.get("product"):
        questions.append("What specific product or part are you looking for?")
    if not lead_fields.get("drawing_available"):
        questions.append("Could you share the drawing, STEP file, or sample?")
    if not lead_fields.get("quantity"):
        questions.append("What quantity do you need?")
    if not lead_fields.get("material"):
        questions.append("What material do you require?")
    if not lead_fields.get("country"):
        questions.append("Which country will the products be shipped to?")
    if not lead_fields.get("email"):
        questions.append("Could you leave your email for follow-up?")
    return questions[:4]


def merge_lead_fields(old: dict, new: dict) -> dict:
    """合并两轮对话的线索字段，新值非空时覆盖旧值，产品切换时重置关联字段。

    策略：
    - new 非空 → 覆盖 old
    - new 为空 → 保留 old（同一产品补充细节时不丢历史信息）
    - 产品名变化时 → drawing_available 随新产品重置（旧图纸不适用于新产品）
    """
    merged = dict(old)
    old_product = old.get("product")
    new_product = new.get("product")
    product_changed = bool(old_product and new_product and old_product != new_product)

    for key in ("product", "quantity", "country", "email", "material", "drawing_available"):
        new_val = new.get(key)
        if new_val is not None:
            merged[key] = new_val
        elif product_changed and key == "drawing_available":
            merged[key] = None  # 产品切换 → 旧图纸信息作废
        if key not in merged:
            merged[key] = old.get(key)
    return merged


def score_lead(lead_fields: dict) -> int:
    """对线索字段打分，评估询盘价值（0-100）。

    评分规则：
    - quantity >= 500: +25, >= 2000: +40
    - drawing_available: +20
    - country 已填写: +15
    - material 已填写: +10
    - product 已填写: +10
    - email 已填写: +5
    满分 100。
    """
    score = 0
    qty = lead_fields.get("quantity")
    if qty is not None:
        try:
            qty = int(qty)
            if qty >= 2000:
                score += 40
            elif qty >= 500:
                score += 25
        except (TypeError, ValueError):
            pass
    if lead_fields.get("drawing_available"):
        score += 20
    if lead_fields.get("country"):
        score += 15
    if lead_fields.get("material"):
        score += 10
    if lead_fields.get("product"):
        score += 10
    if lead_fields.get("email"):
        score += 5
    return score


# 高价值询盘阈值：评分 >= 70 视为高价值
HIGH_VALUE_THRESHOLD = 70
