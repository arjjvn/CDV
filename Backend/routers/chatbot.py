import logging
from typing import Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from RAG.retrieval import rag

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Chatbot"])


@router.post("/chat")
@router.post("/chatbot/chat")
async def chat_endpoint(
    request: Request,
    question: Optional[str] = Form(None)
):
    """
    Real-time AI Chatbot for official disaster guidelines.
    Optimized: No cookie storage or session history persistence.
    """
    clean_q = (question or "").strip()

    if not clean_q:
        try:
            body = await request.json()
            clean_q = (body.get("question") or body.get("message") or "").strip()
        except Exception:
            pass

    if not clean_q:
        return JSONResponse(
            status_code=400,
            content={"success": False, "answer": "Please ask a question."}
        )

    try:
        bot_answer = await run_in_threadpool(rag, clean_q)
    except Exception as exc:
        logger.error("RAG retrieval error: %s", exc)
        bot_answer = "I am currently unable to retrieve specific disaster guidelines. Please contact the 112 Emergency Hotline for immediate relief."

    is_html_browser = "text/html" in request.headers.get("accept", "") and "application/json" not in request.headers.get("accept", "") and "application/json" not in request.headers.get("content-type", "")

    if is_html_browser:
        referer = request.headers.get("referer") or "/"
        clean_target = referer.split("#")[0]
        return RedirectResponse(url=f"{clean_target}#chatWindow", status_code=303)

    return JSONResponse(content={"success": True, "answer": bot_answer})
