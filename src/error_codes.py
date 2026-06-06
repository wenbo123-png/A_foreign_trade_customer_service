"""标准错误码定义 —— 调用方可程序化判断错误类型，而非解析 answer 文本。"""

from enum import Enum


class ErrorCode(str, Enum):
    """API 标准错误码枚举。

    E001-E002: 请求层错误（客户端问题）
    E003-E004: LLM 层错误（服务端降级处理）
    E005:     内部未知错误
    """
    EMPTY_INPUT = "E001"       # 输入为空或纯空白
    INVALID_REQUEST = "E002"   # 请求体不是合法 JSON
    LLM_FAILED = "E003"        # LLM API 调用失败（网络/鉴权/超时）
    PARSE_FAILED = "E004"      # LLM 返回非法 JSON，解析/修复失败，已触发降级
    INTERNAL_ERROR = "E005"    # 未预期的内部错误


# 每个错误码对应的默认描述信息
ERROR_MESSAGES = {
    ErrorCode.EMPTY_INPUT: "Input message is empty. Please provide a question.",
    ErrorCode.INVALID_REQUEST: "Invalid JSON body. Please check your request format.",
    ErrorCode.LLM_FAILED: "LLM API call failed. Fallback to mock mode triggered.",
    ErrorCode.PARSE_FAILED: "LLM returned invalid JSON. Fallback response generated.",
    ErrorCode.INTERNAL_ERROR: "An unexpected error occurred. Please try again.",
}
