import json
import traceback

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import design_agent as agent

app = FastAPI(title="System Design Visualizer API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten to your frontend's domain in production
    allow_methods=["*"],
    allow_headers=["*"],
)


class DesignRequest(BaseModel):
    query: str
    variant: str = "mvp"  # "mvp" or "scale"


class ReviewRequest(BaseModel):
    design: dict


class ChatRequest(BaseModel):
    design: dict
    review: dict = {}
    question: str
    history: list[dict] = []


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/design")
def create_design(req: DesignRequest):
    """Non-streaming: returns the complete design JSON in one response, since the
    frontend needs a fully valid structure to render — a partial diagram mid-stream
    isn't useful the way partial text is."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Describe a system to design.")
    try:
        design = agent.generate_design(req.query, req.variant)
        return design
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Design generation failed: {str(e)}")


@app.post("/api/review")
def create_review(req: ReviewRequest):
    """Non-streaming: same reasoning as /api/design — the risk list needs to be
    valid JSON to render as cards."""
    if not req.design.get("components"):
        raise HTTPException(status_code=400, detail="No design provided to review.")
    try:
        review = agent.review_design(req.design)
        return review
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Review generation failed: {str(e)}")


@app.post("/api/chat")
def chat(req: ChatRequest):
    """Streamed — free-form Q&A about the design, grounded in its components and review."""

    def event_stream():
        try:
            prompt = agent.build_chat_prompt(req.design, req.review, req.question, req.history)
            for raw_event in agent.stream_chat(prompt):
                yield f"data: {raw_event}\n\n"
        except Exception as e:
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
