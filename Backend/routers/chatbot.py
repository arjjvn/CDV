
import logging

from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from starlette.concurrency import run_in_threadpool


from RAG.retrieval import answer_question


logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chatbot"])


# ==================================================
# BROWSER REQUEST DETECTION
# ==================================================

def is_browser(request: Request) -> bool:

    accept = request.headers.get("accept", "")

    return (
        "text/html" in accept
        and "application/json" not in accept
    )


# ==================================================
# SAFE BROWSER REDIRECT
# ==================================================

def browser_redirect(request: Request):

    referer = urlsplit(
        request.headers.get("referer", "/")
    )

    path = referer.path

    if not path.startswith("/") or path.startswith("//"):

        path = "/"

    target = path

    if referer.query:

        target += f"?{referer.query}"

    return RedirectResponse(
        f"{target}#chatWindow",
        status_code=303
    )


# ==================================================
# EXTRACT USER QUESTION
# ==================================================

async def get_question(request: Request) -> str:

    try:

        content_type = request.headers.get(
            "content-type",
            ""
        ).lower()

        if "application/json" in content_type:

            data = await request.json()

        else:

            data = await request.form()

        if not isinstance(data, dict) and not hasattr(
            data,
            "get"
        ):

            return ""

        return str(
            data.get("question")
            or data.get("message")
            or ""
        ).strip()

    except Exception:

        logger.exception(
            "Unable to read chatbot request."
        )

        return ""


# ==================================================
# MAIN CHAT ENDPOINT
# ==================================================

@router.post("/chat")
@router.post("/chatbot/chat")
async def chat_endpoint(request: Request):

    question = await get_question(request)

    # ------------------------------------------
    # VALIDATE QUESTION
    # ------------------------------------------

    if not question:

        return JSONResponse(
            {
                "success": False,
                "answer": "Please enter a question.",
                "sources": []
            },
            status_code=400
        )

    try:

        # Run synchronous RAG and Ollama operations
        # outside the asynchronous event loop.

        result = await run_in_threadpool(
            answer_question,
            question
        )

        answer = result.get(
            "answer",
            ""
        )

        if not answer:

            raise RuntimeError(
                "Chatbot generated an empty response."
            )

        # --------------------------------------
        # BROWSER FORM RESPONSE
        # --------------------------------------

        if is_browser(request):

            return browser_redirect(request)

        # --------------------------------------
        # API / JAVASCRIPT RESPONSE
        # --------------------------------------

        return JSONResponse(
            {
                "success": True,
                "answer": answer,
                "sources": result.get(
                    "sources",
                    []
                ),
                "retrieved_chunks": result.get(
                    "retrieved_chunks",
                    0
                ),
                "response_time": result.get(
                    "response_time",
                    0
                ),
                "response_mode": result.get(
                    "retrieval_mode",
                    "general_llm"
                )
            },
            status_code=200
        )

    except Exception:

        logger.exception(
            "CDVH chatbot generation error."
        )

        # This is only for an actual generation
        # or application failure, not missing PDF data.

        return JSONResponse(
            {
                "success": False,
                "answer": (
                    "I'm temporarily unable to generate "
                    "a response. Please try again shortly. "
                    "For immediate emergencies in India, "
                    "call 112."
                ),
                "sources": []
            },
            status_code=503
        )
