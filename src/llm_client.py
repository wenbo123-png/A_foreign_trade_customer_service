"""LLM 客户端 —— 支持真实 LLM（OpenAI/DashScope）和 Mock 规则引擎双模式。"""

import json
import os
import re
from openai import OpenAI
from abc import ABC, abstractmethod
from .retriever import Retriever
from .lead_extractor import extract_lead_fields, generate_follow_up_questions

# Mock 模式下用于内容词匹配的英文停用词表
STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "do", "does", "did",
    "can", "could", "will", "would", "shall", "should", "may", "might",
    "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us", "them",
    "my", "your", "his", "its", "our", "their", "mine", "yours", "hers", "ours",
    "to", "of", "in", "for", "on", "with", "at", "by", "from", "as", "into",
    "about", "what", "which", "who", "whom", "how", "when", "where",
    "and", "but", "or", "not", "no", "yes", "if", "that", "this", "these", "those",
    "be", "have", "has", "had", "been", "being", "am",
    "please", "need", "based", "also", "very", "just", "than", "then", "so",
}

# Mock 模式下判定用户问题超出业务范围的关键词
NON_SCOPE_KEYWORDS = [
    "plastic", "wood", "toy", "consumer good", "retail product",
    "electronic", "textile", "fabric", "food", "chemical",
]


def build_context(retrieved: list[tuple[dict, float]]) -> str:
    """将检索结果拼接为 LLM 可读的上下文字符串。"""
    if not retrieved:
        return "No relevant knowledge found."
    parts = []
    for doc, score in retrieved:
        parts.append(f"[{doc['id']}] (relevance: {score:.2f}) {doc['text']}")
    return "\n".join(parts)


class LLMClient(ABC):
    """LLM 客户端抽象基类。"""

    @abstractmethod
    def generate(self, system_prompt: str, user_message: str) -> str:
        ...


class RealLLMClient(LLMClient):
    """真实 LLM 客户端 —— 通过 OpenAI 兼容 API 调用。

    根据 LLM_PROVIDER 环境变量自动选择配置：
    - dashscope → 阿里百炼（qwen 系列）
    - openai    → OpenAI（gpt 系列）
    各 provider 有独立的 API Key、Base URL、Model 环境变量。
    """

    _PROVIDER_CONFIG = {
        "dashscope": {
            "api_key_var": "DASHSCOPE_API_KEY",
            "base_url_var": "DASHSCOPE_BASE_URL",
            "base_url_default": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "model_var": "DASHSCOPE_MODEL",
            "model_default": "qwen3.7-max",
        },
        "openai": {
            "api_key_var": "OPENAI_API_KEY",
            "base_url_var": "OPENAI_BASE_URL",
            "base_url_default": "https://api.openai.com/v1",
            "model_var": "OPENAI_MODEL",
            "model_default": "gpt-5.4-mini",
        },
    }

    def __init__(self):
        provider = os.environ.get("LLM_PROVIDER", "openai").strip().lower()
        cfg = self._PROVIDER_CONFIG.get(provider, self._PROVIDER_CONFIG["openai"])

        self.client = OpenAI(
            api_key=os.environ.get(cfg["api_key_var"], ""),
            base_url=os.environ.get(cfg["base_url_var"], cfg["base_url_default"]),
        )
        self.model = os.environ.get(cfg["model_var"], cfg["model_default"])
        self.timeout = 30.0

    def generate(self, system_prompt: str, user_message: str) -> str:
        """调用 LLM API，返回模型原始输出文本。超时或网络错误抛出 RuntimeError。"""
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=0.2,
                timeout=self.timeout,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            raise RuntimeError(f"LLM API call failed: {e}")


class MockLLMClient(LLMClient):
    """Mock 规则引擎 —— 不依赖外部 API，用关键词和规则生成回答。

    工作流程：
    1. 解析用户提示词，提取问题文本和访客信息
    2. BM25 检索知识库
    3. 根据检索结果：无匹配 → _no_match()，有匹配 → _matched()
    4. _matched() 中判断是否超范围/时间敏感，决定 need_human
    5. 规则拼接回答文本，公式计算 confidence
    """

    def __init__(self):
        self.retriever = Retriever()

    # ==================== 公共入口 ====================

    def generate(self, system_prompt: str, user_message: str) -> str:
        """Mock 模式主入口：解析提示词 → 检索 → 规则生成 JSON。"""
        question, visitor_info = self._parse_prompt(user_message)
        retrieved = self.retriever.search(question, top_k=3)
        matched_docs = [d for d, _ in retrieved]
        lead_fields = extract_lead_fields(question, visitor=visitor_info, matched_docs=matched_docs)

        if not retrieved:
            result = self._no_match(lead_fields)
        else:
            result = self._matched(question, retrieved, lead_fields)

        return json.dumps(result, ensure_ascii=False)

    # ==================== 提示词解析 ====================

    def _parse_prompt(self, user_message: str) -> tuple[str, dict]:
        """从标准提示词模板中提取访客问题和访客信息。"""
        visitor_info = {}
        m = re.search(r"Visitor country:\s*(\S+)", user_message)
        if m and m.group(1).lower() not in ("unknown", "none", ""):
            visitor_info["country"] = m.group(1)
        m = re.search(r"Visitor email:\s*(\S+)", user_message)
        if m and m.group(1).lower() not in ("none", ""):
            visitor_info["email"] = m.group(1)
        m = re.search(r"Visitor question:\s*(.+?)(?:\n\s*\n|\nRespond|\n\s*$)", user_message, re.DOTALL)
        return (m.group(1).strip(), visitor_info) if m else (user_message, visitor_info)

    # ==================== 回答生成 ====================

    def _matched(self, question: str, retrieved: list[tuple[dict, float]], lead_fields: dict) -> dict:
        """检索有结果时的回答生成：判断超范围/时间敏感 → 拼接回答 → 算分。"""
        top_score = retrieved[0][1]
        prod_docs = [(d, s) for d, s in retrieved if d["type"] == "product"]
        faq_docs = [(d, s) for d, s in retrieved if d["type"] == "faq"]

        # 两条触发人工跟进的条件
        is_out_of_scope = self._is_out_of_scope(question, prod_docs)
        is_timeline_sensitive = bool(re.search(
            r"(next week|tomorrow|urgent|asap|rush|express|fast delivery)",
            question.lower()
        ))
        need_human = is_out_of_scope or is_timeline_sensitive

        answer = self._build_answer(question, prod_docs, faq_docs, is_out_of_scope, need_human)
        sources = self._build_sources(retrieved)

        # 置信度公式：需人工时压制到 0.55，否则根据检索分和有效文档数计算
        if need_human:
            confidence = min(0.55, 0.30 + top_score * 0.15)
        else:
            n_meaningful = len([d for d, _ in retrieved if d["type"] != "company"])
            confidence = min(0.95, 0.50 + top_score * 0.25 + n_meaningful * 0.05)

        return {
            "answer": answer,
            "language": "en",
            "confidence": round(confidence, 4),
            "sources": sources,
            "need_human": need_human,
            "lead_fields": lead_fields,
            "follow_up_questions": generate_follow_up_questions(lead_fields),
            "trace_id": "",
        }

    def _no_match(self, lead_fields: dict) -> dict:
        """检索无结果：返回固定话术，标记需人工跟进。"""
        return {
            "answer": (
                "Thank you for your inquiry. Your question is outside our current "
                "knowledge base. Our sales team will follow up with you shortly."
            ),
            "language": "en",
            "confidence": 0.2,
            "sources": [],
            "need_human": True,
            "lead_fields": lead_fields,
            "follow_up_questions": generate_follow_up_questions(lead_fields),
            "trace_id": "",
        }

    # ==================== 回答拼装 ====================

    def _build_answer(self, question: str, prod_docs, faq_docs, is_out_of_scope: bool, need_human: bool) -> str:
        """规则引擎核心：逐层拼接回答句子。

        拼接顺序：产品信息 → FAQ 匹配 → 人工跟进提示。
        使用内容词重叠来判断 FAQ 是否与问题相关。
        """
        q_cw = self._cw(question)
        sentences = []

        # 产品信息：取最高分产品的名称 + MOQ + 定制方式
        if prod_docs:
            prod = prod_docs[0][0]
            name = prod["text"].split(" Materials")[0] if " Materials" in prod["text"] else ""
            sentences.append(f"Yes, we can manufacture {name}.")
            text = prod["text"]
            for field in ["MOQ", "Lead time", "Customization"]:
                m = re.search(rf"{field}:\s*(.*?)(?:\.|$)", text)
                if m:
                    val = m.group(1).strip()
                    if field == "MOQ":
                        sentences.append(f"The minimum order quantity is {val}.")
                    elif field == "Customization":
                        sentences.append(f"We accept {val}.")

        if is_out_of_scope:
            # 超范围：只保留最相关的 FAQ 答案，追加转人工提示
            for doc, _ in faq_docs:
                if self._any_overlap(q_cw, doc["text"]):
                    a = re.search(r"A:\s*(.*)", doc["text"])
                    if a:
                        sentences = [a.group(1).strip()]
                        sentences.append("Your inquiry has been forwarded to our sales team for further assistance.")
                        break
        else:
            # 正常范围：追加所有内容词有重叠的 FAQ 答案
            for doc, _ in faq_docs:
                a = re.search(r"A:\s*(.*)", doc["text"])
                if not a:
                    continue
                ans = a.group(1).strip()
                if ans in " ".join(sentences):
                    continue
                if self._any_overlap(q_cw, doc["text"]):
                    sentences.append(ans)

        # 时间敏感但不超范围：追加转人工提示
        if need_human and not is_out_of_scope:
            sentences.append(
                "For specific timeline and shipping details, our sales team will follow up with you."
            )

        if not sentences:
            return (
                "Thank you for your inquiry. Could you please provide more details "
                "about your specific requirements so we can assist you better?"
            )

        result = " ".join(sentences)
        if not result.endswith((".", "!", "?")):
            result += "."
        return result

    def _build_sources(self, retrieved: list[tuple[dict, float]]) -> list[dict]:
        """提取来源引用：FAQ 取回答部分，产品取前 100 字符，公司取最后两句。"""
        sources = []
        for doc, _ in retrieved:
            text = doc["text"]
            if doc["type"] == "faq":
                m = re.search(r"A:\s*(.*)", text)
                quote = m.group(1).strip() if m else text[:100]
            elif doc["type"] == "product":
                quote = text[:100]
            else:
                parts = text.split(". ")
                quote = ". ".join(parts[-2:]) if len(parts) > 1 else text[:100]
            sources.append({"id": doc["id"], "quote": quote})
        return sources[:5]

    # ==================== 辅助方法 ====================

    def _cw(self, text: str) -> set:
        """提取内容词：小写分词后去掉停用词。"""
        return set(text.lower().split()) - STOP_WORDS

    def _any_overlap(self, q_words: set, doc_text: str) -> bool:
        """判断问题中的内容词是否与文档有重叠。
        使用子串匹配处理词形变化（如 sample/samples、ship/shipping）。
        """
        doc_lower = doc_text.lower()
        for w in q_words:
            if len(w) <= 2:
                continue
            if w in doc_lower:
                return True
        return False

    def _is_out_of_scope(self, question: str, prod_docs: list) -> bool:
        """基于关键词判定问题是否超出业务范围。"""
        q_lower = question.lower()
        for kw in NON_SCOPE_KEYWORDS:
            if kw in q_lower:
                return True
        return False


def get_llm_client() -> LLMClient:
    """LLM 客户端工厂函数：根据环境变量 LLM_PROVIDER 选择对应实现。"""
    provider = os.environ.get("LLM_PROVIDER", "mock").strip().lower()
    if provider == "mock":
        return MockLLMClient()
    elif provider in ("openai", "dashscope"):
        return RealLLMClient()
    else:
        return MockLLMClient()
