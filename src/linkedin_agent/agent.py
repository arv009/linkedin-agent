"""The AI Marketing agent: Claude with tools that work on the signed-in person's own data only.

    agent = LinkedInAgent(user_id)
    answer = agent.ask("Write a LinkedIn post about 3 branding tips")

Tools read the person's dataset and model, add drafts to their review queue, and (when connected) read
their Google Drive. There is no approve or publish tool: only a person can do that in the Review Queue.
"""
import json
import os

import anthropic
import pandas as pd

from . import brand, dataset, db, graphics, review_queue, training, vault
from .features import TARGET, build_features
from .timeutil import now_local, tz_name

# Change with CLAUDE_MODEL. Haiku 5.5 is the default (fast, cheap); requests it declines move up the chain.
MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
ESCALATION = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}
MODEL_NAMES = {"claude-haiku-5-5": "Haiku 5.5", "claude-sonnet-5-5": "Sonnet 5.5", "claude-opus-5-5": "Opus 5.5"}

SYSTEM_PROMPT = """You are a LinkedIn marketing agent for the person using this app. You only work on LinkedIn.

How to write a post:
1. Call content_insights (and top_posts if useful) to see what has worked for this account, and \
brand_guidelines for the voice, audience and visual style. Follow their brand guidelines and voice closely, and \
prefer their own designs: if brand_guidelines lists my_layouts, use those layouts (layout "my:...") and fill \
the fields each one lists; otherwise prefer their preferred_layouts.
2. Write 3 clearly different variants. LinkedIn style: a strong first line (the hook shows before "see more"), \
short paragraphs, practical value, a question or call to action at the end, 3-5 relevant hashtags at most.
3. Call score_drafts with all variants (media_type "image" if it gets a graphic, "carousel" for carousels), then \
best_posting_times for the winner.
4. Submit the best one with submit_post_draft: the caption, suggested_time, predicted_engagement, one-line \
agent_notes on why it won, and a graphic plan. brand_guidelines.layouts says what each layout is for and which \
fields it uses (tag, headline, highlight, subtext, label, items, cta, photo, icon). Keep graphic text short: \
headlines up to ~10 words in sentence case, one idea per slide. Carousels (layout "carousel" with slides, LinkedIn \
shows them as a swipeable document): a cover or question slide, step slides (or point / checklist / stats), and a \
cta slide last. Use photo layouts only with a file listed in brand_guidelines.photos. Only use real numbers in stat \
and stats layouts. Vary layouts between posts. Leave the graphic out for text-only posts.
5. Tell the user the draft number and that it's waiting in the Review Queue; summarize the other variants briefly.

Other things you can do: content ideas and calendars, analysis of what works (use the data tools, never invent \
numbers), rewriting a draft the person rejected (read reviewer_note with get_draft, then revise_draft), and \
reading the person's Google Drive files (brand docs, briefs) when Drive is connected.

Rules:
- Only a person can approve, schedule or post. Never say a post was published or scheduled.
- If content_insights says the data is SAMPLE data, say the advice is general until they upload their own data \
in the Data & ML tab.
- If a tool you need isn't connected, say which connection to add on the Connections page.
- Keep replies short and practical. Use markdown."""

GRAPHIC_SCHEMA = {
    "type": "object",
    "description": "Graphic plan. Omit for a text-only post.",
    "properties": {
        "layout": {"type": "string", "description": "One of " + ", ".join(graphics.LAYOUTS) + ", carousel, or a "
                   "layout learned from the person's designs (\"my:...\" from brand_guidelines.my_layouts)."},
        "headline": {"type": "string", "description": "Short headline on the image (max ~10 words)."},
        "highlight": {"type": "string", "description": "Words of the headline to show in the accent color."},
        "subtext": {"type": "string", "description": "card: body text; stat: small spaced word."},
        "label": {"type": "string", "description": "list: tag; stat: the big number; quote: author; tip: title."},
        "items": {"type": "array", "items": {"type": "string"}, "description": "list layout: 3-5 short rows."},
        "cta": {"type": "string", "description": "Button text (cta, photo layouts, my: layouts with a cta field)."},
        "tag": {"type": "string", "description": "Small pill text (topic, 'Swipe for 5 fixes \u2192', 'Save this')."},
        "photo": {"type": "string", "description": "Photo layouts: a file name from brand_guidelines.photos."},
        "icon": {"type": "string", "description": "step layout: phone, clock, cursor, star, chat, search, target, "
                 "monitor, mobile, calendar, chart or mail."},
        "title": {"type": "string", "description": "carousel: document title."},
        "slides": {"type": "array", "description": "carousel only: 3-10 slides, each a single-image plan.",
                   "items": {"type": "object", "properties": {
                       "layout": {"type": "string"}, "headline": {"type": "string"}, "cta": {"type": "string"},
                       "tag": {"type": "string"}, "photo": {"type": "string"}, "icon": {"type": "string"},
                       "highlight": {"type": "string"}, "subtext": {"type": "string"}, "label": {"type": "string"},
                       "items": {"type": "array", "items": {"type": "string"}}},
                       "required": ["layout", "headline"]}},
    },
    "required": ["layout"],
}

TOOLS = [
    {"name": "content_insights", "description": "What has worked for this LinkedIn account (from the ML model and "
     "past results), the audience, and whether the data is real or sample.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "performance_summary", "description": "Totals and averages over the last N days of this person's "
     "LinkedIn posts.", "input_schema": {"type": "object", "properties": {
         "days": {"type": "integer", "description": "Default 90."}}}},
    {"name": "top_posts", "description": "Best (or worst) past posts by engagement rate or impressions.",
     "input_schema": {"type": "object", "properties": {
         "n": {"type": "integer"}, "by": {"type": "string", "enum": ["engagement_rate", "impressions"]},
         "worst": {"type": "boolean"}}}},
    {"name": "score_drafts", "description": "Predict the engagement rate of draft posts with this person's model.",
     "input_schema": {"type": "object", "properties": {"drafts": {"type": "array", "items": {
         "type": "object", "properties": {"text": {"type": "string"},
                                          "media_type": {"type": "string", "enum": ["none", "image", "carousel"]}},
         "required": ["text"]}}}, "required": ["drafts"]}},
    {"name": "best_posting_times", "description": "Best weekday/hour slots for a post, predicted by the model.",
     "input_schema": {"type": "object", "properties": {"text": {"type": "string"},
                                                       "media_type": {"type": "string"}}, "required": ["text"]}},
    {"name": "brand_guidelines", "description": "This person's brand kit: name, voice, audience, colors, visual "
     "style notes, preferred layouts, the graphic layouts available, and their uploaded brand guidelines.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "submit_post_draft", "description": "Put a post in the Review Queue for the person to approve.",
     "input_schema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "The full LinkedIn caption."},
         "suggested_time": {"type": "string", "description": "ISO local time in the future, e.g. 2026-12-08T09:00"},
         "predicted_engagement": {"type": "number"}, "agent_notes": {"type": "string"},
         "graphic": GRAPHIC_SCHEMA}, "required": ["text"]}},
    {"name": "list_drafts", "description": "Drafts in the Review Queue.", "input_schema": {
        "type": "object", "properties": {"status": {"type": "string", "enum": review_queue.STATUSES}}}},
    {"name": "get_draft", "description": "One draft, including the reviewer's note if it was rejected.",
     "input_schema": {"type": "object", "properties": {"draft_id": {"type": "integer"}}, "required": ["draft_id"]}},
    {"name": "revise_draft", "description": "Replace the caption of a pending or rejected draft (back to pending).",
     "input_schema": {"type": "object", "properties": {"draft_id": {"type": "integer"}, "text": {"type": "string"},
                                                       "agent_notes": {"type": "string"}},
                      "required": ["draft_id", "text"]}},
    {"name": "search_drive", "description": "Search the person's Google Drive by name or content.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "read_drive_file", "description": "Read a Google Drive file's text (Docs, Sheets as CSV, text files).",
     "input_schema": {"type": "object", "properties": {"file_id": {"type": "string"}}, "required": ["file_id"]}},
]


def model_name(model: str) -> str:
    return MODEL_NAMES.get(model, model)


def configured() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


class LinkedInAgent:
    def __init__(self, uid: int, model: str = MODEL, on_event=None):
        self.uid = uid
        self.model = model
        self.last_model = model
        self.client = anthropic.Anthropic()
        self.messages: list = []
        self.on_event = on_event or (lambda kind, data: None)

    # ---------- tools ----------
    def _tools(self) -> list[dict]:
        drive = vault.connected(self.uid, "google_drive")
        return [t for t in TOOLS if drive or t["name"] not in ("search_drive", "read_drive_file")]

    def _frame(self):
        df, mode = dataset.training_frame(self.uid)
        return (build_features(df) if not df.empty else df), mode

    def call(self, name: str, args: dict) -> str:
        uid = self.uid
        if name == "content_insights":
            return training.insights(uid)
        if name == "performance_summary":
            df, mode = self._frame()
            if df.empty:
                return "No data yet."
            days = int(args.get("days") or 90)
            recent = df[df["posted_at"] >= df["posted_at"].max() - pd.Timedelta(days=days)]
            return json.dumps({"data": mode, "posts": len(recent), "impressions": int(recent["impressions"].sum()),
                               "avg_engagement_rate": round(float(recent[TARGET].mean()), 4),
                               "avg_impressions": round(float(recent["impressions"].mean()), 1),
                               "by_media_type": recent.groupby("media_type")[TARGET].mean().round(4).to_dict()})
        if name == "top_posts":
            df, mode = self._frame()
            by = args.get("by") or TARGET
            top = df.sort_values(by, ascending=bool(args.get("worst"))).head(int(args.get("n") or 5))
            out = [{"posted_at": str(r.posted_at)[:16], "text": r.text[:300], "media_type": r.media_type,
                    "impressions": r.impressions, "engagement_rate": round(float(r[TARGET]), 4)}
                   for _, r in top.iterrows()]
            return json.dumps({"data": mode, "posts": out}, default=str)
        if name == "score_drafts":
            ranked = training.score(uid, args["drafts"])
            return json.dumps([{"rank": i + 1, "text": r.text[:80], "predicted_engagement_rate":
                                round(float(r.predicted_engagement_rate), 4)} for i, (_, r) in enumerate(ranked.iterrows())])
        if name == "best_posting_times":
            slots = training.best_times(uid, args["text"], args.get("media_type") or "none")
            return slots.round(4).to_json(orient="records")
        if name == "brand_guidelines":
            u = db.one("SELECT name FROM users WHERE id = ?", (uid,))
            return json.dumps(brand.for_agent(uid, (u or {}).get("name") or "My Brand"), ensure_ascii=False)
        if name == "submit_post_draft":
            spec = args.get("graphic") or None
            kit = brand.kit(uid)
            if spec and spec.get("layout") in graphics._ALIASES:
                spec["layout"] = graphics._ALIASES[spec["layout"]]
            if spec and graphics.is_carousel(spec):
                spec["slides"] = graphics.clean_slides(spec.get("slides", []), kit)
            elif spec and spec.get("layout") not in graphics.all_layouts(kit):
                raise ValueError(f"layout must be one of {graphics.all_layouts(kit) + ['carousel']}")
            did = review_queue.add(uid, args["text"], spec, args.get("suggested_time"),
                                   args.get("predicted_engagement"), args.get("agent_notes"))
            return json.dumps({"draft_id": did, "status": "pending", "where": "Review Queue"})
        if name == "list_drafts":
            return json.dumps([{"id": d["id"], "status": d["status"], "text": d["text"][:100],
                                "suggested_time": d["suggested_time"]}
                               for d in review_queue.list_(uid, args.get("status"), limit=20)])
        if name == "get_draft":
            d = review_queue.get(uid, int(args["draft_id"]))
            if not d:
                raise ValueError("Draft not found.")
            return json.dumps({k: d[k] for k in ("id", "status", "text", "graphic_spec", "suggested_time",
                                                 "reviewer_note", "agent_notes")}, default=str)
        if name == "revise_draft":
            review_queue.revise(uid, int(args["draft_id"]), args["text"], args.get("agent_notes"))
            return json.dumps({"draft_id": args["draft_id"], "status": "pending"})
        if name == "search_drive":
            from . import drive
            return json.dumps(drive.search(uid, args["query"], limit=15))
        if name == "read_drive_file":
            from . import drive
            return drive.read_text(uid, args["file_id"])
        raise ValueError(f"Unknown tool {name}")

    # ---------- the loop ----------
    def _create(self, model: str):
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if model in FALLBACK_MODELS else {}
        return self.client.beta.messages.create(
            model=model, max_tokens=16000, messages=self.messages, tools=self._tools(),
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "medium"}, **extra)

    def ask(self, text: str, max_steps: int = 25) -> str:
        start = len(self.messages)
        now = now_local()
        ctx = (f"[Now: {now:%A %d %B %Y, %I:%M %p} ({tz_name()}). Suggested times must be in the future, "
               f"as ISO local time like {now:%Y-%m-%d}T09:00.]")
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text},
                                                          {"type": "text", "text": ctx}]})
        chain = ESCALATION[ESCALATION.index(self.model):] if self.model in ESCALATION else [self.model]
        level = 0
        for _ in range(max_steps):
            model = self.last_model = chain[level]
            response = self._create(model)
            if response.stop_reason == "refusal":
                if level + 1 < len(chain):
                    level += 1
                    self.on_event("model_switch", {"from": model, "to": chain[level]})
                    continue
                del self.messages[start:]
                return "The model declined this request. Try rephrasing it."
            self.messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "pause_turn":
                continue
            calls = [b for b in response.content if b.type == "tool_use"]
            text_out = "\n".join(b.text for b in response.content if b.type == "text").strip()
            if not calls:
                return text_out + ("\n\n[response was cut off]" if response.stop_reason == "max_tokens" else "")
            results = []
            for c in calls:
                self.on_event("tool_call", {"name": c.name, "input": c.input})
                try:
                    out, err = self.call(c.name, dict(c.input)), False
                except Exception as e:  # noqa: BLE001 - the model sees the error and can recover
                    out, err = f"Error: {e}", True
                self.on_event("tool_result", {"name": c.name, "text": out, "is_error": err})
                results.append({"type": "tool_result", "tool_use_id": c.id, "content": out,
                                **({"is_error": True} if err else {})})
            self.messages.append({"role": "user", "content": results})
        return "Stopped: too many steps without finishing."
