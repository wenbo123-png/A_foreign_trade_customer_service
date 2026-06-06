"""知识库检索模块 —— BM25 关键词匹配。"""

import json
import re
from pathlib import Path
from rank_bm25 import BM25Okapi

KNOWLEDGE_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "company_knowledge.json"


def _tokenize(text: str) -> list[str]:
    """英文小写分词：提取所有字母和数字组成的 token。"""
    return re.findall(r"[a-zA-Z0-9]+", text.lower())


class Retriever:
    """BM25 知识库检索器。

    初始化时从 company_knowledge.json 构建文档库：
    - 1 条公司概览（C001）
    - 3 条产品信息（P001-P003）
    - 5 条常见问答（F001-F005）
    每条文档保留 id 以便最终输出时引用来源。
    """

    def __init__(self):
        with open(KNOWLEDGE_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)

        self.docs: list[dict] = []
        corpus: list[list[str]] = []

        # 公司信息
        company = raw["company"]
        self.docs.append({
            "id": company["id"],
            "type": "company",
            "text": f"{company['name']} {company['business']} located in {company['location']}. "
                    f"Markets: {', '.join(company['markets'])}. "
                    f"Capabilities: {'; '.join(company['capabilities'])}.",
        })
        corpus.append(_tokenize(self.docs[-1]["text"]))

        # 产品信息
        for prod in raw["products"]:
            text = (f"{prod['name']} Materials: {', '.join(prod['materials'])}. "
                    f"MOQ: {prod['moq']}. Lead time: {prod['lead_time']}. "
                    f"Customization: {prod['customization']}.")
            self.docs.append({
                "id": prod["id"],
                "type": "product",
                "text": text,
            })
            corpus.append(_tokenize(text))

        # 常见问答
        for faq in raw["faq"]:
            text = f"Q: {faq['question']} A: {faq['answer']}"
            self.docs.append({
                "id": faq["id"],
                "type": "faq",
                "text": text,
            })
            corpus.append(_tokenize(text))

        # 构建 BM25 索引
        self.bm25 = BM25Okapi(corpus)
        self._corpus = corpus

    def search(self, query: str, top_k: int = 3) -> list[tuple[dict, float]]:
        """检索与 query 最相关的 top_k 篇文档，返回 (文档, BM25分数) 列表。"""
        if not query or not query.strip():
            return []
        tokens = _tokenize(query)
        if not tokens:
            return []
        # 计算所有文档的 BM25 分数，按分数降序排列
        scores = self.bm25.get_scores(tokens)
        indexed_scores = list(enumerate(scores))
        indexed_scores.sort(key=lambda x: x[1], reverse=True)

        # 仅返回分数 > 0 的文档
        results = []
        for idx, score in indexed_scores[:top_k]:
            if score > 0:
                results.append((self.docs[idx], float(score)))
        return results
