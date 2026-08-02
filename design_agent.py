"""
System Design Visualizer — agent core.

Three distinct LLM calls, each with a different reliability requirement,
which is deliberate:
  1. generate_design()  — MUST return valid, renderable JSON. Non-streaming,
                           uses response_format=json_object for reliability.
  2. review_design()    — a second pass acting as a principal engineer
                           critiquing the first pass. Also structured JSON,
                           non-streaming, so the risk list renders cleanly.
  3. stream_chat()       — free-form Q&A grounded in the design + review.
                           Streamed, since here readability of partial output
                           matters more than parseable structure.
"""

import os
import json
from typing import Generator

from openai import OpenAI

client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")

VALID_TYPES = ("client", "cdn", "load_balancer", "service", "cache", "database", "queue", "storage", "external")


# ---------- Design generation ----------

def build_design_prompt(query: str, variant: str) -> str:
    variant_instruction = {
        "mvp": (
            "Design the SIMPLEST architecture that correctly solves this — the kind you'd actually "
            "ship first. Minimize moving parts and cost. No premature optimization: skip caching, "
            "sharding, or queues unless the problem genuinely requires them from day one."
        ),
        "scale": (
            "Design an architecture that can handle the STATED SCALE reliably — include the caching, "
            "load balancing, redundancy, and data partitioning strategies needed to actually meet the "
            "load described. Justify each addition against the MVP version rather than adding "
            "complexity for its own sake."
        ),
    }.get(variant, "")

    return f"""You are a principal-level system design engineer. Design an architecture for this system:

"{query}"

{variant_instruction}

Respond with ONLY a JSON object (no markdown fences, no preamble) matching exactly this schema:

{{
  "title": "short descriptive title",
  "components": [
    {{
      "id": "short_snake_case_id",
      "label": "Human-readable name",
      "type": "one of: {', '.join(VALID_TYPES)}",
      "tier": 0,
      "description": "1-2 sentences on what this component does here",
      "tech": "specific technology choice, e.g. 'PostgreSQL' or 'Redis'",
      "tradeoffs": "1-2 sentences on why this choice over alternatives, and what it costs you"
    }}
  ],
  "edges": [
    {{ "from": "component_id", "to": "component_id", "label": "short description of what flows here" }}
  ],
  "capacity_estimates": [
    {{ "metric": "e.g. Peak QPS", "value": "e.g. ~1,200 req/s", "calculation": "the back-of-envelope math, briefly shown" }}
  ],
  "assumptions": ["explicit assumption you made to do this design, e.g. read:write ratio"]
}}

Rules:
- "tier" is an integer layout layer: 0 = client-facing, increasing as data flows deeper into the system (load balancers, then services, then caches/queues, then databases/storage). Components that operate in parallel at the same depth should share a tier.
- Include realistic capacity estimates with the actual napkin math shown (assume reasonable numbers if the prompt doesn't specify exact scale, and state that assumption).
- Keep it to 5-9 components — enough to be real, not so many it's unreadable.
- Every edge's "from" and "to" must reference an id that exists in "components".
- Do not wrap the JSON in markdown code fences.
"""


def generate_design(query: str, variant: str = "mvp") -> dict:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": build_design_prompt(query, variant)}],
        response_format={"type": "json_object"},
        temperature=0.4,
    )
    design = json.loads(response.choices[0].message.content)
    _validate_design(design)
    design["variant"] = variant
    design["query"] = query
    return design


def _validate_design(design: dict):
    if "components" not in design or not design["components"]:
        raise ValueError("Model returned a design with no components.")
    ids = {c["id"] for c in design["components"]}
    for edge in design.get("edges", []):
        if edge.get("from") not in ids or edge.get("to") not in ids:
            raise ValueError(f"Edge references an unknown component: {edge}")


# ---------- Design review (self-critique pass) ----------

def build_review_prompt(design: dict) -> str:
    design_summary = json.dumps({
        "title": design.get("title"),
        "components": design.get("components"),
        "edges": design.get("edges"),
        "assumptions": design.get("assumptions"),
    }, indent=2)

    return f"""You are a principal engineer doing a design review of a colleague's proposed architecture. Be rigorous and specific — this review is only useful if it's honest, not if it's reassuring.

## Proposed design
{design_summary}

## Instructions
Respond with ONLY a JSON object (no markdown fences) matching this schema:

{{
  "summary": "2-3 sentence overall assessment — is this design sound for what it claims to handle?",
  "risks": [
    {{
      "severity": "high | medium | low",
      "component_id": "the component id this risk relates to, or 'general' if it's architecture-wide",
      "issue": "the specific problem — single point of failure, bottleneck, cost, missing piece, etc.",
      "mitigation": "a concrete, specific fix — not vague advice"
    }}
  ]
}}

Look specifically for: single points of failure, components that will bottleneck under the stated load, missing operational concerns (monitoring, backups, security/auth), and unnecessary complexity that adds cost without clear benefit. List 3-6 risks, ordered by severity (high first). If the design is genuinely solid on some dimension, don't invent a risk just to fill space — but don't go easy on real problems either.
"""


def review_design(design: dict) -> dict:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": build_review_prompt(design)}],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    review = json.loads(response.choices[0].message.content)
    if "risks" not in review:
        review["risks"] = []
    return review


# ---------- Grounded chat about the design ----------

def build_chat_prompt(design: dict, review: dict, question: str, history: list = None) -> str:
    design_context = json.dumps({
        "title": design.get("title"),
        "components": design.get("components"),
        "edges": design.get("edges"),
        "capacity_estimates": design.get("capacity_estimates"),
        "assumptions": design.get("assumptions"),
    }, indent=2)
    review_context = json.dumps(review, indent=2) if review else "(not yet reviewed)"

    history_block = ""
    if history:
        lines = [f"{'User' if h['role'] == 'user' else 'You'}: {h['content']}" for h in history[-6:]]
        history_block = "## Recent conversation\n" + "\n".join(lines) + "\n\n"

    return f"""You are the system design engineer who proposed this architecture, answering follow-up questions about it. Be specific and grounded in the actual design below — reference component names directly rather than speaking abstractly.

## The design
{design_context}

## Design review notes
{review_context}

{history_block}## Question
{question}

## Instructions
Answer like an engineer defending/explaining real design choices in an interview — specific, willing to acknowledge tradeoffs and limitations honestly, 3-6 sentences unless the question needs more. Do not use markdown headers.
"""


def stream_chat(prompt: str) -> Generator[str, None, None]:
    stream = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        stream=True,
        temperature=0.4,
    )
    for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield json.dumps({"type": "token", "content": delta})
    yield json.dumps({"type": "done"})
