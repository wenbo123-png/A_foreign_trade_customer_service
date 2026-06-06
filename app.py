#!/usr/bin/env python3
"""JH Auto Parts —— 外贸独立站客服 Agent 入口。

用法：
  CLI 模式：  python app.py "你的问题"
  API 模式：  python app.py --serve [--port 8000]
"""

import argparse
import json
import os
import sys
import threading
import webbrowser
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse
import uvicorn
from dotenv import load_dotenv

load_dotenv()


# 延迟导入 Agent，避免循环依赖
def _get_agent():
    from src.agent import Agent
    return Agent()


def run_cli(message: str):
    agent = _get_agent()
    result = agent.reply(message)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def run_api(port: int):

    agent = _get_agent()

    app = FastAPI(title="JH Auto Parts Customer Service Agent")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.post("/chat")
    async def chat(request: Request):
        try:
            body = await request.json()
        except Exception:
            # E002: 请求体不是合法 JSON
            return JSONResponse(
                status_code=400,
                content={
                    "answer": "Invalid JSON body. Please check your request format.",
                    "language": "en",
                    "confidence": 0.0,
                    "sources": [],
                    "need_human": False,
                    "lead_fields": {},
                    "follow_up_questions": [],
                    "trace_id": "",
                    "error_code": "E002",
                    "error_detail": "Request body is not valid JSON.",
                },
            )

        message = body.get("message", "")
        visitor = body.get("visitor", {})
        session_id = body.get("session_id", "")

        if not message or not message.strip():
            # E001: 输入为空
            return JSONResponse(
                status_code=400,
                content={
                    "answer": "Input message is empty. Please provide a question.",
                    "language": "en",
                    "confidence": 0.0,
                    "sources": [],
                    "need_human": False,
                    "lead_fields": {},
                    "follow_up_questions": [],
                    "trace_id": "",
                    "error_code": "E001",
                    "error_detail": "Message field is missing or empty.",
                },
            )

        result = agent.reply(message, visitor, session_id=session_id)
        result["session_id"] = session_id
        return JSONResponse(content=result)

    @app.get("/health")
    async def health():
        provider = os.environ.get("LLM_PROVIDER", "mock").strip().lower()
        return {"status": "ok", "provider": provider}

    @app.get("/leads")
    async def get_leads(min_score: int = 0):
        """获取高价值询盘列表（>=70 分自动入库），支持按最低分数筛选（如 ?min_score=70）。"""
        leads = agent.get_leads(min_score=min_score)
        return JSONResponse(content={
            "total": len(leads),
            "min_score": min_score,
            "leads": leads,
        })

    static_dir = os.path.join(os.path.dirname(__file__), "static")
    if os.path.isdir(static_dir):
        @app.get("/")
        async def serve_index():
            return FileResponse(os.path.join(static_dir, "index.html"))

        app.mount("/static", StaticFiles(directory=static_dir), name="static")

    print(f"\n  JH Auto Parts Customer Service Agent")
    print(f"  API server running at: http://localhost:{port}")
    print(f"  Chat page at:          http://localhost:{port}/")
    print(f"  API docs at:           http://localhost:{port}/docs")
    print(f"  Health check:          http://localhost:{port}/health\n")

    url = f"http://localhost:{port}"
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()

    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")


def main():
    parser = argparse.ArgumentParser(
        description="JH Auto Parts Customer Service Agent"
    )
    parser.add_argument(
        "message", nargs="?", default=None,
        help="Question to ask the agent (CLI mode)"
    )
    parser.add_argument(
        "--serve", action="store_true",
        help="Start HTTP API server"
    )
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("PORT", 8000)),
        help="API server port (default: 8000)"
    )
    args = parser.parse_args()

    if args.serve:
        run_api(args.port)
    elif args.message is not None:
        run_cli(args.message)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
