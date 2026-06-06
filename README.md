# JH Auto Parts — 外贸独立站客服 Agent

基于 BM25 检索 + Mock/Real LLM 双模式的外贸客服 Agent，为 JH Auto Parts（宁波汽车金属零件制造商）提供智能客服问答，支持 CLI 和 HTTP API 两种使用方式。

## 技术栈

- **语言**：Python 3.10+
- **Web 框架**：FastAPI + Uvicorn
- **检索**：BM25（rank-bm25），基于关键词匹配
- **LLM**：OpenAI 兼容 API（真实模式）/ 规则引擎（Mock 模式），支持 DashScope 和 OpenAI 两种 provider
- **前端**：纯 HTML + JavaScript 聊天页面（FastAPI 托管）
- **日志**：JSONL 格式写入 `logs/app.log`
- **数据**：内置 JSON 知识库（9 条记录：1 条公司概览 + 3 条产品 + 5 条 FAQ）

## 项目结构

```
├── app.py                        # 入口：CLI 单次问答 / API 服务
├── src/
│   ├── agent.py                  # 核心编排：检索 → LLM → JSON 修复 → 日志 → 线索累积
│   ├── retriever.py              # BM25 知识库检索器
│   ├── llm_client.py             # LLM 客户端（RealLLMClient + MockLLMClient + 工厂函数）
│   ├── lead_extractor.py         # 客户线索抽取（产品/材质/数量/国家/图纸）+ 线索评分
│   ├── json_fixer.py             # JSON 解析/修复/校验（4 层降级策略）
│   ├── error_codes.py            # 标准错误码（E001-E005）
│   └── logger_setup.py           # 全链路 trace 日志
├── prompts/
│   ├── system_prompt.txt         # LLM 系统提示词（业务规则 + 输出格式）
│   ├── system_prompt_default.txt # 兜底系统提示词（prompt 文件缺失时使用）
│   ├── user_prompt_template.txt  # 用户提示词模板（注入知识库上下文和线索历史）
│   └── retry_hint.txt            # LLM 输出非法 JSON 时的重试提示
├── schema/
│   └── output_schema.json        # 输出 JSON Schema（含 error_code/error_detail）
├── static/
│   └── index.html                # 聊天页面（支持多轮对话、来源展示、线索面板）
├── knowledge/
│   └── company_knowledge.json    # 内置企业知识库
├── tests/
│   ├── test_cases.json           # 5 条测试用例（含预期行为描述）
│   ├── test_runner.py            # 自动化测试主脚本（运行全部 5 条用例 + 断言）
│   ├── test_scenarios.py         # 6 种边界场景测试
│   ├── test_session_unit.py      # 多轮对话/线索累积/追问递减单元测试
│   ├── test_error_codes_unit.py  # 错误码枚举和错误响应结构单元测试
│   ├── test_json_fixer_unit.py   # JSON 4 层解析策略单元测试
│   └── test_lead_extractor_unit.py # 线索抽取/合并/评分单元测试
├── logs/
│   └── app.log                   # 运行时自动生成（JSONL 格式）
├── leads/
│   └── leads.json                # 高价值询盘持久化文件（运行时自动生成）
├── .env.example                  # 环境变量模板
├── .gitignore
├── requirements.txt
└── README.md
```

## 安装

```bash
pip install -r requirements.txt
```

## 启动

### CLI 模式（默认 Mock，无需 API Key）

```bash
python app.py "Can you make custom stainless steel brackets based on my drawing?"
```

输出标准 JSON 到 stdout。

### API 服务模式

```bash
python app.py --serve
```

启动后访问：
- 聊天页面：http://localhost:8000/
- API 文档 (Swagger)：http://localhost:8000/docs
- 健康检查：http://localhost:8000/health
- POST `/chat` 接口

### 使用真实 LLM

1. 复制 `.env.example` 为 `.env`
2. 设置 `LLM_PROVIDER`，填入对应的 API Key 和 Model


不配置任何 API Key 或设置 `LLM_PROVIDER=mock` 时，自动使用 Mock 规则引擎模式。

### 运行截图
![运行截图1.png](%E8%BF%90%E8%A1%8C%E6%88%AA%E5%9B%BE/%E8%BF%90%E8%A1%8C%E6%88%AA%E5%9B%BE1.png)
![运行截图2.png](%E8%BF%90%E8%A1%8C%E6%88%AA%E5%9B%BE/%E8%BF%90%E8%A1%8C%E6%88%AA%E5%9B%BE2.png)
## 运行测试

项目包含 **6 个自动化测试文件**，全部可在无网络环境下运行（强制 Mock 模式）。

### 主测试套件（基于 test_cases.json 的 5 条用例）

```bash
python tests/test_runner.py          # 运行全部，输出 PASS/FAIL
python tests/test_runner.py --verbose  # 打印完整 JSON 响应
python tests/test_runner.py --output results.json  # 输出结果到 JSON 文件
```

### 6 种边界场景测试

```bash
python tests/test_scenarios.py
```

覆盖：知识库命中、知识库无匹配、问题模糊、线索抽取、非法 JSON 降级、空输入。

### 单元测试

```bash
python tests/test_session_unit.py      # 线索累积、追问递减、Session 隔离、评分递增、询盘持久化
python tests/test_error_codes_unit.py  # 错误码枚举、错误响应结构
python tests/test_json_fixer_unit.py   # JSON 4 层解析、字段补齐、confidence 钳制
python tests/test_lead_extractor_unit.py # 线索抽取、合并、评分、追问生成
```

### 手动命令行测试

```bash
# T001: 定制不锈钢支架（知识库有答案 → 正常引用来源）
python app.py "Can you make custom stainless steel brackets based on my drawing?"

# T002: MOQ 查询（直接命中产品信息）
python app.py "What is the MOQ for CNC aluminum parts?"

# T003: 寄送样品+时间约束（触发 need_human=true）
python app.py "Can you ship 30 samples to Germany next week?"

# T004: 超范围问题（塑料玩具 → need_human=true，不编造）
python app.py "Do you sell plastic toys?"

# T005: 完整询盘（抽取数量/材质/国家/产品）
python app.py "I need 2000 carbon steel brackets, powder coated, shipped to Mexico. What do you need for quotation?"
```
也可在前端手动输入测试。

## API 接口

### POST /chat

**请求：**
```json
{
  "session_id": "demo-001",
  "message": "Can you make custom stainless steel brackets?",
  "visitor": {
    "country": "Germany",
    "email": ""
  }
}
```

**响应字段：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `answer` | string | 给访客的回答，优先英文 |
| `language` | string | 回答语言（en） |
| `confidence` | number | 置信度 0.0-1.0 |
| `sources` | array | 知识库引用，含 id 和 quote |
| `need_human` | boolean | 是否需要人工跟进 |
| `lead_fields` | object | 抽取的客户线索（product/quantity/country/material/drawing_available/email）|
| `follow_up_questions` | array | 建议追问列表 |
| `lead_score` | number | 询盘价值评分 0-100（>=70 为高价值） |
| `trace_id` | string | 请求唯一追踪 ID |
| `session_id` | string | 多轮对话会话 ID |
| `error_code` | string/null | 错误码（E001-E005），正常时为 null |
| `error_detail` | string/null | 错误详情，正常时为 null |

### GET /health

返回服务健康状态和当前 LLM provider。

### GET /leads?min_score=70

获取高价值询盘列表，支持按最低分数筛选。

## 数据流

```
用户问题 → BM25 检索 Top-3 → 拼接上下文 + 线索历史 → LLM 生成
    → 4 层 JSON 解析/修复 → 字段校验/补齐 → 线索合并/评分
    → 高价值询盘存储 → JSONL 日志写入 → 返回结构化 JSON
```

## Mock vs Real LLM

| 特性 | Mock 模式 | Real LLM 模式 |
|------|----------|---------------|
| 外部 API | 不需要 | 需要 API Key |
| 检索 | BM25 | BM25 |
| 回答生成 | 规则模板拼接 | LLM 生成 |
| JSON 稳定性 | 100% 确定 | 可能失败（有 4 层修复 + 重试 + 降级兜底） |
| 默认 | 是 | 需配置 .env |

Mock 模式工作流程：关键词解析 → BM25 检索 → 规则判断（超范围/时间敏感）→ 模板拼接回答 → 公式计算 confidence。

## 必须处理的 6 种边界场景

| 场景 | 处理方式 |
|------|----------|
| 知识库有明确答案 | 正常回答，引用 sources，confidence 偏高 |
| 知识库无相关信息 | `need_human=true`，confidence 低（0.2），不编造 |
| 问题太模糊 | 回答中要求补充信息，生成 follow_up_questions |
| 有询盘线索 | 正则+关键词抽取产品/数量/国家/材质/图纸 |
| LLM 返回非法 JSON | Markdown 提取 → 花括号提取 → 常见错误修复 → 重试 → 降级 Mock |
| 输入为空 | 返回 error_code=E001，明确错误信息，不崩溃 |

## 错误码

| 错误码 | 含义 | 触发条件 |
|--------|------|----------|
| E001 | 输入为空 | message 缺失或纯空白 |
| E002 | 非法请求 | 请求体不是合法 JSON |
| E003 | LLM 调用失败 | LLM API 网络/鉴权/超时错误 |
| E004 | JSON 解析失败 | LLM 返回非法 JSON，所有修复策略均失败 |
| E005 | 内部错误 | 未预期的异常 |

正常响应中 `error_code` 和 `error_detail` 均为 `null`。

## 加分项实现

- **多轮对话线索累积**：基于 `session_id` 跨轮合并线索字段，支持产品切换时重置关联字段（如图纸）
- **高价值询盘导出**：询盘达到评分阈值（>=70）时，自动写入 `leads/leads.json` 持久化保存。同时提供 `GET /leads?min_score=N` API 供程序化查询。评分模型基于 数量/图纸/国家/材质/产品/邮箱加权计算
- **清晰错误码**：E001-E005 枚举，`error_code` + `error_detail` 字段，调用方可程序化判断
- **单元测试**：6 个测试文件，覆盖核心逻辑、边界场景、JSON 修复、线索抽取、多轮对话

## 日志

每次请求记录为一行 JSON（JSONL），写入 `logs/app.log`：

- `timestamp`：UTC 时间戳
- `trace_id`：请求唯一追踪 ID
- `raw_input`：原始输入（message + visitor + session_id）
- `retrieved_docs`：检索到的知识库文档（含 id、text、BM25 分数）
- `llm_raw_output`：LLM 原始输出文本
- `final_output`：最终标准化 JSON 输出
- `error`：错误信息（如有）
- `fallback_triggered`：是否触发降级

## AI 工具使用说明

1. **使用了哪些 AI 工具**：Claude Code（调用deepseek-v4 pro），用于代码生成和调试辅助
2. **自己完成/修改的部分**：
   - 整体架构设计（数据流编排、模块职责划分）
   - BM25 检索方案选型
   - 线索字段合并策略（产品切换时重置关联字段、话题切换检测）
   - JSON 4 层降级解析策略
   - 线索评分模型（加权公式 + 高价值阈值）
   - system prompt 的规则编写和调优
3. **已知限制**：
   - 知识库仅 9 条记录（1 公司 + 3 产品 + 5 FAQ），覆盖产品类别有限
   - BM25 为纯关键词匹配，无法处理同义词、语义相近但用词不同的表达
   - 不能保存历史会话上下文，无法实现多轮对话记忆
   - 无用户认证和权限控制，无请求频率限制
   - 无数据库持久化，不适合生产环境直接部署
   - HTTP API 不支持 SSE 流式输出
   - 聊天页面为纯前端实现，没有消息历史本地持久化
   - 不支持中文问答
   - 没有实现后台页面
