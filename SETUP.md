# System Design Visualizer — Setup & Usage Guide

Describe a system in plain English. Get back an interactive architecture diagram, real capacity math, an honest self-critique review, and a chat interface to defend the design's tradeoffs — the way you'd actually reason through a system design interview.

---

## 1. Structure
```
system-design-visualizer/
├── backend/
│   ├── main.py           # FastAPI app: /api/design, /api/review, /api/chat
│   ├── design_agent.py   # prompt building, validation, streaming
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    └── index.html        # SVG diagram renderer + review + chat, no build step
```

## 2. Backend setup

```bash
cd system-design-visualizer/backend
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env              # add your OPENAI_API_KEY
export $(cat .env | grep -v '^#' | xargs)   # Windows: see other projects' SETUP.md for the PowerShell equivalent
uvicorn main:app --reload --port 8002
```
*(Port 8002 — keeps it distinct from Repo Doctor's 8000 and Interview Me's 8001 if running all three.)*

Check `http://localhost:8002/api/health` → `{"status":"ok"}`.

## 3. Frontend setup

```bash
cd system-design-visualizer/frontend
python3 -m http.server 5502
```
Open `http://localhost:5502`. Confirm the **Backend** field says `http://localhost:8002`.

## 4. Use it

1. Type a system description, or click one of the example chips (e.g. "URL shortener, 10M users").
2. Choose **MVP** (simplest correct design) or **Scale-Ready** (built for the stated load) — you can generate both and compare.
3. Click **Generate Design** — takes 5-15 seconds since it's a full structured JSON generation, not a token stream.
4. Explore the diagram: **click any component** to see its description, technology choice, and tradeoffs in the detail panel below.
5. Click **Run Review** to get a principal-engineer-style critique: single points of failure, bottlenecks, missing operational concerns, ranked by severity with concrete mitigations.
6. Use the **chat** at the bottom to ask anything about the design — "why Redis over Memcached here?", "what breaks first at 10x load?" — answers are grounded in the actual diagram and review.
7. **Export SVG** to save the diagram as a file you can drop into a portfolio page or interview prep notes.

## 5. Why some parts stream and some don't (worth knowing if asked)

The design and review endpoints are **not** streamed — they return complete JSON in one response. This is deliberate: the frontend needs a fully valid structure to render the diagram, and a half-formed JSON object mid-stream isn't useful the way half-formed text is. The chat endpoint **is** streamed, because there readability of partial output matters more than structural validity.

## 6. Common issues

| Problem | Fix |
|---|---|
| "Design generation failed" | Occasionally the model returns JSON that doesn't validate (e.g. an edge referencing a component that doesn't exist) — just click Generate again; validation catches and reports this instead of silently rendering a broken diagram |
| Diagram looks cramped/overlapping | Very complex prompts can generate more components than the layout algorithm handles gracefully — try a more specific prompt (add a scale number, narrow the scope) |
| `401` from OpenAI | Check `OPENAI_API_KEY` in `.env` |
| Chat says nothing / errors | Make sure a design has been generated first — chat needs a design as context |

## 7. Deploying
Same pattern as the other two projects:
- **Backend** → Render, root dir `backend`, build `pip install -r requirements.txt`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`.
- **Frontend** → Vercel/Netlify static, update the default Backend URL in `index.html` first.

## 8. Honest limitations (know these before an interview asks)
- The layout algorithm is a simple tiered grid, not a general graph layout engine — it works well for the layered client→service→data shape most system designs have, but wouldn't handle unusual topologies gracefully.
- Capacity estimates are the model's back-of-envelope math, not verified against real benchmarks — treat them as a starting point for discussion, not ground truth.
- No persistence — designs aren't saved between sessions. If you want to keep one, export the SVG and save the review/chat text manually.
