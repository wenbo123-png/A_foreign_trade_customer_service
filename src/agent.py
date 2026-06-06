"""Agent 核心编排模块 —— 串联检索 → LLM 调用 → JSON 修复 → 日志记录。"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from .retriever import Retriever
from .llm_client import LLMClient, MockLLMClient, get_llm_client, build_context
from .json_fixer import parse_and_validate
from .lead_extractor import merge_lead_fields, generate_follow_up_questions, score_lead, HIGH_VALUE_THRESHOLD
from .logger_setup import log_trace
from .error_codes import ErrorCode, ERROR_MESSAGES

# LLM 返回非法 JSON 时的最大重试次数
MAX_RETRIES = 1

_PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
_LEADS_FILE = Path(__file__).resolve().parent.parent / "leads" / "leads.json"

def _load_prompt(filename: str, default: str) -> str:
    """从 prompts/ 目录加载提示词文件，文件缺失时降级为内置默认值。"""
    try:
        return (_PROMPTS_DIR / filename).read_text(encoding="utf-8").strip()
    except (OSError, FileNotFoundError):
        return default


def _default_system_prompt() -> str:
    """加载默认系统提示词：优先从文件读取，文件丢失时使用最小化内置兜底。"""
    try:
        return (_PROMPTS_DIR / "system_prompt_default.txt").read_text(encoding="utf-8").strip()
    except (OSError, FileNotFoundError):
        return (
            "You are a customer service agent for JH Auto Parts, "
            "a custom automotive metal parts manufacturer in Ningbo, China. "
            "Only answer based on knowledge context. "
            "If no relevant info, set need_human=true. "
            "Output ONLY valid JSON, no markdown, no extra text."
        )


SYSTEM_PROMPT = _load_prompt("system_prompt.txt", _default_system_prompt())
USER_PROMPT_TEMPLATE = _load_prompt(
    "user_prompt_template.txt",
    "".join([
        "Visitor country: {visitor_country}\n",
        "Visitor email: {visitor_email}\n",
        "Knowledge context:\n",
        "{context}\n\n",
        "{accumulated_leads}\n\n",
        "Visitor question: {message}\n\n",
        "Respond in JSON:\n",
    ])
)
RETRY_HINT = _load_prompt(
    "retry_hint.txt",
    "\n\n[Your previous output was invalid JSON. Error: {error}. Please output valid JSON only.]"
)


class Agent:
    """客服 Agent 核心编排器。

    数据流：用户问题 → BM25 检索知识库 → 构建提示词 → LLM 生成 →
            JSON 解析/修复 → 日志记录 → 返回结果。
    支持自动重试和 Mock 降级。
    """

    def __init__(self, llm_client: LLMClient | None = None):
        self.retriever = Retriever()
        self.llm = llm_client or get_llm_client()
        # 多轮对话 session 存储：{session_id: {"lead_fields": {...}}}
        self.sessions: dict[str, dict] = {}
        # 高价值询盘存储列表（内存），供 /leads API 查询
        self.leads: list[dict] = []

    def reply(self, message: str, visitor: dict | None = None,
              session_id: str = "") -> dict:
        """处理单次对话：检索 + LLM 生成 + JSON 修复 + 日志，返回标准 JSON。

        session_id: 多轮对话标识，同一 session 会累积线索字段。
        """
        trace_id = str(uuid.uuid4())
        visitor = visitor or {}
        raw_input = {"message": message, "visitor": visitor, "session_id": session_id}

        # 空输入直接返回错误，不走后续流程
        if not message or not message.strip():
            error_result = self._error_response(
                ERROR_MESSAGES[ErrorCode.EMPTY_INPUT], trace_id,
                error_code=ErrorCode.EMPTY_INPUT,
            )
            log_trace(
                trace_id=trace_id,
                raw_input=raw_input,
                final_output=error_result,
                error="Empty input message",
            )
            return error_result

        # 多轮对话：加载该 session 已累积的线索字段
        accumulated_leads = {}
        if session_id and session_id in self.sessions:
            accumulated_leads = dict(self.sessions[session_id].get("lead_fields", {}))

        # BM25 检索知识库 Top-3 相关文档
        retrieved = self.retriever.search(message, top_k=3)

        # 话题切换检测：新问题涉及非业务范围关键词 → 清空历史线索
        _out_of_scope_keywords = [
            "plastic", "wood", "toy", "consumer good", "retail product",
            "electronic", "textile", "fabric", "food", "chemical",
        ]
        is_new_topic = any(
            kw in message.lower() for kw in _out_of_scope_keywords
        )
        if accumulated_leads and is_new_topic:
            accumulated_leads = {}

        # 拼接检索上下文，构建用户提示词（包含已累积的线索）
        context = build_context(retrieved)
        leads_hint = self._format_accumulated_leads(accumulated_leads)
        user_prompt = USER_PROMPT_TEMPLATE.format(
            visitor_country=visitor.get("country", "unknown"),
            visitor_email=visitor.get("email", "none"),
            context=context,
            accumulated_leads=leads_hint,
            message=message,
        )

        llm_raw_output = ""
        fallback = False
        error_msg = None

        # 调用 LLM，失败时重试一次，仍失败则降级到 Mock
        for attempt in range(MAX_RETRIES + 1):
            try:
                llm_raw_output = self.llm.generate(
                    system_prompt=SYSTEM_PROMPT,
                    user_message=user_prompt,
                )
                result = parse_and_validate(llm_raw_output, trace_id=trace_id)
                result["trace_id"] = trace_id
                result.setdefault("error_code", None)
                result.setdefault("error_detail", None)
                break
            except Exception as e:
                error_msg = str(e)
                if attempt < MAX_RETRIES:
                    # 重试：在提示词末尾追加错误提示
                    user_prompt += RETRY_HINT.format(error=e)
                else:
                    # 彻底失败，降级到 Mock 模式兜底
                    fallback = True
                    result = self._fallback_mock(message, visitor, trace_id)
                    # 根据异常类型设置对应的错误码
                    if "LLM API call failed" in error_msg:
                        result["error_code"] = ErrorCode.LLM_FAILED
                    elif "Unable to parse" in error_msg:
                        result["error_code"] = ErrorCode.PARSE_FAILED
                    else:
                        result["error_code"] = ErrorCode.INTERNAL_ERROR
                    result["error_detail"] = error_msg

        # 多轮对话：合并本轮抽取的线索与历史线索，存回 session
        if session_id:
            new_leads = result.get("lead_fields", {})
            merged_leads = merge_lead_fields(accumulated_leads, new_leads)
            result["lead_fields"] = merged_leads
            # 基于合并后的完整线索重新生成追问
            result["follow_up_questions"] = generate_follow_up_questions(merged_leads)
            # 存回 session
            self.sessions.setdefault(session_id, {})
            self.sessions[session_id]["lead_fields"] = merged_leads

        # 高价值询盘判定：评分达到阈值则存入 leads 列表
        final_leads = result.get("lead_fields", {})
        lead_score = score_lead(final_leads)
        result["lead_score"] = lead_score
        if lead_score >= HIGH_VALUE_THRESHOLD:
            timestamp = datetime.now(timezone.utc).isoformat()
            lead = {
                "trace_id": trace_id,
                "session_id": session_id,
                "timestamp": timestamp,
                "lead_fields": final_leads,
                "score": lead_score,
            }
            self.leads.append(lead)
            self._save_lead(lead)

        # 全链路日志写入 JSONL
        log_trace(
            trace_id=trace_id,
            raw_input=raw_input,
            retrieved_docs=retrieved,
            llm_raw_output=llm_raw_output,
            final_output=result,
            error=error_msg,
            fallback_triggered=fallback,
        )
        return result

    @staticmethod
    def _format_accumulated_leads(leads: dict) -> str:
        """将已累积的线索格式化为提示词片段，仅输出有值的字段。"""
        if not leads:
            return "No previously collected lead information."
        parts = ["Previously collected lead information:"]
        for key in ("product", "quantity", "country", "email", "material", "drawing_available"):
            val = leads.get(key)
            if val is not None and val != "":
                parts.append(f"  - {key}: {val}")
        return "\n".join(parts)

    def get_leads(self, min_score: int = 0) -> list[dict]:
        """获取已存储的高价值询盘列表，可按最低分数筛选。"""
        if min_score <= 0:
            return list(self.leads)
        return [lead for lead in self.leads if lead["score"] >= min_score]

    def _save_lead(self, lead: dict):
        """将高价值询盘追加写入 leads.json（JSON 数组，格式化缩进）。

        先读取已有记录 → 追加新记录 → 完整写回，保证文件始终是合法 JSON。
        同时同步 self.leads，确保内存与文件一致。
        """
        existing: list[dict] = []
        if _LEADS_FILE.exists():
            try:
                with open(_LEADS_FILE, "r", encoding="utf-8") as f:
                    existing = json.load(f)
                if not isinstance(existing, list):
                    existing = []
            except (json.JSONDecodeError, OSError):
                existing = []
        existing.append(lead)
        _LEADS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(_LEADS_FILE, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
        self.leads = existing

    def _fallback_mock(self, message: str, visitor: dict, trace_id: str) -> dict:
        """真实 LLM 失败时，降级使用 Mock 规则引擎生成回答。"""
        mock = MockLLMClient()
        raw = mock.generate(SYSTEM_PROMPT, message)
        result = parse_and_validate(raw, trace_id=trace_id)
        result["trace_id"] = trace_id
        result.setdefault("error_code", None)
        result.setdefault("error_detail", None)
        return result

    def _error_response(self, msg: str, trace_id: str,
                        error_code: ErrorCode | None = None,
                        error_detail: str | None = None) -> dict:
        """构建标准格式的错误响应，包含 error_code 和 error_detail。"""
        return {
            "answer": msg,
            "language": "en",
            "confidence": 0.0,
            "sources": [],
            "need_human": False,
            "lead_fields": {
                "product": None, "quantity": None, "country": None,
                "email": None, "material": None, "drawing_available": None,
            },
            "follow_up_questions": [],
            "trace_id": trace_id,
            "error_code": error_code,
            "error_detail": error_detail,
        }
