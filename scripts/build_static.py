"""Builds the hand-authored cards: header, project cards and the stack card.

Run locally after editing the content below:  python scripts/build_static.py
(The stats cards are produced separately by generate_stats.py in CI.)
"""
from __future__ import annotations

from svgkit import ROOT, Doc, text_width, wrap

OUT = ROOT / "assets"

# --------------------------------------------------------------------------
# Content. Edit here, re-run, commit.
# --------------------------------------------------------------------------
FEATURED = {
    "label": "NOW BUILDING",
    "name": "INVR",
    "kicker": "Quantitative analysis of NSE equities.",
    "desc": (
        "Scores any NSE stock across 4 trading timeframes with 20+ technical indicators "
        "and 15 weighted gates. A 5-node LangGraph agent narrates the verdict but never "
        "computes it: the verdict is injected after inference, so the model cannot invent "
        "a financial claim. A tutoring agent with per-user memory explains it in plain language."
    ),
    "stack": ["FastAPI", "LangGraph", "Groq", "Supabase Postgres", "React", "Medallion ETL"],
    "metrics": [
        ("20+", "technical indicators feeding the scoring engine"),
        ("15", "weighted gates decide the verdict, not the LLM"),
        ("5-node", "LangGraph agent with structured outputs and tool calls"),
        ("75–80%", "directional accuracy, 2-year backtest"),
    ],
    "live": "invr-drab.vercel.app",
}

PROJECTS = [
    {
        "slug": "creaseiq",
        "label": "SHIPPED · DEC 2026",
        "name": "CreaseIQ",
        "desc": (
            "A personalised cricket companion. A deterministic engine decides what matters to "
            "each fan and backs it with historical evidence; Gemini only explains it, behind a "
            "grounding check that rejects any number not in the evidence."
        ),
        "metric": ("2.5M", "deliveries across 7,530 matches of evidence"),
        "stack": ["Next.js", "FastAPI", "DuckDB + Parquet", "Gemini"],
        "status": "LIVE",
    },
    {
        "slug": "spendstream",
        "label": "SHIPPED · MAR 2026",
        "name": "SpendStream",
        "desc": (
            "Reads the UPI debit alerts your bank already emails you (read-only Gmail access) "
            "and turns them into a categorised monthly budget, on a scheduled medallion pipeline."
        ),
        "metric": ("87.8%", "classification accuracy on 312 hand-labelled debits"),
        "stack": ["FastAPI", "PostgreSQL", "Gmail API", "React", "TF-IDF + embeddings"],
        "status": "LIVE",
    },
    {
        "slug": "lakehouse",
        "label": "DATA ENGINEERING",
        "name": "Modern Data Lakehouse",
        "desc": (
            "A Databricks medallion-architecture pipeline for flight-booking data: incremental "
            "ingestion with Auto Loader, transformations in Delta Live Tables, governance "
            "through Unity Catalog."
        ),
        "metric": None,
        "tagline": "Bronze to silver to gold, fully governed.",
        "stack": ["Databricks", "PySpark", "Delta Live Tables", "Unity Catalog"],
        "status": "CODE",
    },
    {
        "slug": "travelr",
        "label": "TEAM PROJECT · DEC 2025",
        "name": "Travelr",
        "desc": (
            "Matches commuters whose routes overlap. My parts: a custom A* train router over a "
            "station graph, group trip timelines and part of the recommender."
        ),
        "metric": ("0.4–0.6s", "per meet-point recommendation"),
        "stack": ["Flutter", "Firebase", "FastAPI", "WebSockets", "A* routing"],
        "status": "CODE",
    },
]

STACK = [
    ("AGENTS & LLMs", ["LangGraph", "LangChain", "ReAct", "Tool use", "RAG",
                       "Agent memory", "Model evals", "Groq / Gemini"]),
    ("DATA ENGINEERING", ["PySpark", "Databricks", "Delta Live Tables", "Medallion ETL / ELT",
                          "Data modeling", "SSIS", "SSAS (OLAP)"]),
    ("MACHINE LEARNING", ["Transformers", "NLP", "Text classification", "Backtesting"]),
    ("BACKEND", ["Python", "SQL", "FastAPI", "REST", "WebSockets", "Node.js", "Express", "C++", "Git"]),
    ("FRONTEND", ["React", "Next.js", "TypeScript", "Flutter"]),
    ("STORAGE & INFRA", ["PostgreSQL", "Supabase", "DuckDB", "pgvector", "ChromaDB", "Redis", "MongoDB",
                         "Firebase", "AWS", "Vercel"]),
]


# --------------------------------------------------------------------------
def card_frame(d: Doc):
    d.rect(0.5, 0.5, d.w - 1, d.h - 1, fill="surface", stroke="border", rx=14)


def header(theme: str):
    d = Doc(1200, 330, theme, "Yash Ghogale. Data and AI engineering, Mumbai.")
    card_frame(d)
    x = 56
    d.text(x, 74, "DATA ENGINEERING  /  AI AGENTS  /  MUMBAI", "mono5", 13, "accent", spacing=1.6)
    d.text(x - 3, 150, "Yash Ghogale", "display", 70, "text")
    d.spans(x, 204, [("I build data pipelines and AI agents, and keep the", "sans", "text")], size=22)
    d.spans(x, 236, [("model downstream of ", "sans", "text"), ("logic you can test.", "italic", "accent")], size=22)
    d.line(x, 268, 720, 268, "rule")
    d.text(x, 296, "Final-year B.Tech CS (Data Science), DJSCE Mumbai  ·  prev. Analyst Intern, Godrej Infotech",
           "mono", 14.5, "muted")

    # Figure: how the systems are wired (the idea behind INVR and CreaseIQ).
    nx, nw, nh, gap = 884, 256, 40, 20
    d.text(nx, 40, "fig. 1   how I wire an AI system", "mono", 11.5, "faint")
    nodes = [
        ("raw data  →  clean tables", "plain"),
        ("deterministic rules / gates", "plain"),
        ("verdict (tested, auditable)", "hit"),
        ("LLM explains the verdict", "llm"),
    ]
    y0 = 56
    for i, (label, kind) in enumerate(nodes):
        y = y0 + i * (nh + gap)
        if kind == "hit":
            d.rect(nx, y, nw, nh, fill="accent_soft", stroke="accent", rx=6, sw=1.25)
            d.text(nx + 16, y + 25.5, label, "mono5", 13, "accent")
        elif kind == "llm":
            d.rect(nx, y, nw, nh, fill="surface", stroke="muted", rx=6, sw=1.1, dash="4 4")
            d.text(nx + 16, y + 25.5, label, "mono", 13, "muted")
        else:
            d.rect(nx, y, nw, nh, fill="chip", stroke="chip_border", rx=6)
            d.text(nx + 16, y + 25.5, label, "mono", 13, "text")
        if i < len(nodes) - 1:
            ax, ay1, ay2 = nx + 28, y + nh + 3, y + nh + gap - 3
            d.line(ax, ay1, ax, ay2, "faint", 1.2)
            d.path(f"M{ax-4},{ay2-5} L{ax},{ay2} L{ax+4},{ay2-5}", "faint", 1.2)
    # side brackets
    bx = nx - 14
    top, mid_bot = y0, y0 + 3 * (nh + gap) - gap
    d.path(f"M{bx+6},{top} L{bx},{top} L{bx},{mid_bot} L{bx+6},{mid_bot}", "faint", 1)
    d.text(bx - 10, (top + mid_bot) / 2 + 4, "computed", "mono", 11.5, "faint", anchor="end")
    ly = y0 + 3 * (nh + gap)
    d.path(f"M{bx+6},{ly} L{bx},{ly} L{bx},{ly+nh} L{bx+6},{ly+nh}", "faint", 1)
    d.text(bx - 10, ly + nh / 2 + 4, "narrated", "mono", 11.5, "faint", anchor="end")
    return d


def status_badge(d: Doc, right_x: float, y: float, status: str, extra: str | None = None):
    if status == "LIVE":
        label = "LIVE" + (f"  {extra}" if extra else "")
        w = text_width(label, "mono5", 12, 1.2)
        d.text(right_x, y, label, "mono5", 12, "up", anchor="end", spacing=1.2)
        d.circle(right_x - w - 10, y - 4.2, 3.6, "up")
    else:
        d.text(right_x, y, status, "mono5", 12, "faint", anchor="end", spacing=1.2)


def featured(theme: str):
    f = FEATURED
    d = Doc(1200, 360, theme, f"{f['name']}: {f['kicker']}")
    card_frame(d)
    x = 48
    d.text(x, 56, f["label"], "mono5", 13, "accent", spacing=2)
    d.text(x - 2, 122, f["name"], "display", 54, "text")
    d.text(x + text_width(f["name"], "display", 54) + 18, 120, f["kicker"], "italic", 22, "muted")
    y = 162
    for ln in wrap(f["desc"], 620, "sans", 17.5):
        d.text(x, y, ln, "sans", 17.5, "text")
        y += 26
    d.chips(x, 290, f["stack"], 700, size=13.5, h=30)

    # metrics panel
    px, pw = 736, 416
    status_badge(d, 1152, 56, "LIVE", f["live"])
    d.line(px - 24, 84, px - 24, 322, "rule")
    cw, ch = pw / 2, 118
    for i, (num, lab) in enumerate(f["metrics"]):
        cx = px + (i % 2) * cw
        cy = 84 + (i // 2) * ch
        d.text(cx, cy + 46, num, "display5", 38, "accent" if i == 3 else "text")
        ly = cy + 74
        for ln in wrap(lab, cw - 24, "sans", 15):
            d.text(cx, ly, ln, "sans", 15, "muted")
            ly += 20
    d.line(px, 84 + ch - 4, px + pw, 84 + ch - 4, "rule")
    return d


def project(theme: str, p: dict):
    d = Doc(600, 350, theme, f"{p['name']}. {p['desc']}")
    card_frame(d)
    x, r = 36, 564
    d.text(x, 50, p["label"], "mono5", 13.5, "muted", spacing=1.4)
    status_badge(d, r, 50, p["status"])
    d.text(x - 1, 104, p["name"], "display", 36, "text")
    y = 136
    y = 142
    for ln in wrap(p["desc"], r - x, "sans", 17)[:4]:
        d.text(x, y, ln, "sans", 17, "text")
        y += 25
    my = 262
    if p.get("metric"):
        num, lab = p["metric"]
        d.text(x, my, num, "display5", 26, "accent")
        lx = x + text_width(num, "display5", 26) + 14
        d.text(lx, my - 2, lab, "sans", 15, "muted")
    else:
        d.text(x, my - 2, p["tagline"], "italic", 20, "accent")
    d.chips(x, 284, p["stack"], r, size=13, h=30, gap=7)
    return d


def stack(theme: str):
    d = Doc(1200, 100, theme, "Tech stack grouped by the kind of work it is used for")
    lx, cx, r = 48, 260, 1152
    y = 44
    d.text(lx, y, "WHAT I BUILD WITH", "mono5", 13, "accent", spacing=2)
    y += 26
    rows = []
    for label, items in STACK:
        rows.append((y, label))
        end = d.chips(cx, y, items, r, size=14, h=32, gap=8, row_gap=8)
        y = end + 18
    for ry, label in rows:
        d.text(lx, ry + 21, label, "mono", 13.5, "muted", spacing=1.2)
    for ry, _ in rows[1:]:
        d.line(lx, ry - 9, r, ry - 9, "rule")
    d.h = int(y + 14)
    d.parts.insert(0, "")
    frame = Doc(d.w, d.h, theme, "")
    card_frame(frame)
    d.parts[0] = frame.parts[0]
    return d


def main():
    for theme in ("dark", "light"):
        header(theme).save(OUT / f"header-{theme}.svg")
        featured(theme).save(OUT / "projects" / f"invr-{theme}.svg")
        for p in PROJECTS:
            project(theme, p).save(OUT / "projects" / f"{p['slug']}-{theme}.svg")
        stack(theme).save(OUT / f"stack-{theme}.svg")
    print("static cards written to", OUT)


if __name__ == "__main__":
    main()
