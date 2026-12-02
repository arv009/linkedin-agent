"""AI Marketing: chat with the LinkedIn agent. It writes posts from your data and sends them to the Review Queue."""
import json

import anthropic
import streamlit as st
import ui
from ui import uid

from linkedin_agent import agent as ag
from linkedin_agent import dataset, review_queue, vault

ui.header("AI Marketing", "Your LinkedIn strategist and writer. It studies your results first, then puts every post in "
          "the Review Queue for your approval.", eyebrow="Workspace")

ready = ag.configured()
st.session_state.setdefault("chat", [])
st.session_state.setdefault("agent_messages", [])

real = dataset.counts(uid())["real"]
drive = vault.connected(uid(), "google_drive")
st.html(" ".join([
    ui.chip(f"✦ {ag.model_name(ag.MODEL)}", "muted"),
    ui.chip(f"Learning from your {real} posts" if real >= dataset.MIN_REAL else
            f"Learning from example data ({real} of yours)", "scheduled" if real >= dataset.MIN_REAL else "pending"),
    ui.chip("Google Drive connected" if drive else "Google Drive not connected", "scheduled" if drive else "muted"),
]))
if not ready:
    st.warning("The AI needs a Claude API key. Ask your admin to add **ANTHROPIC_API_KEY** to the app's settings.",
               icon=":material/key:")

QUICK = [
    (":material/edit_note:", "Write a post", "Three versions, scored by your model; the best goes to review.",
     "Write a LinkedIn post about {topic}."),
    (":material/view_carousel:", "Carousel", "A swipeable step-by-step document post.",
     "Make a LinkedIn carousel (step-by-step) about {topic}."),
    (":material/lightbulb:", "Post ideas", "10 ideas based on what works for you.",
     "Give me 10 LinkedIn post ideas about {topic}, based on what works for my account."),
    (":material/calendar_month:", "Week plan", "3 posts with days and times from your data.",
     "Plan my LinkedIn posts for next week (3 posts) around {topic}, with days and times from my data."),
    (":material/insights:", "What works?", "An honest read of your results. No topic needed.",
     "Analyse my LinkedIn data: what kinds of posts, formats and times work best, and what should I do more of?"),
]

if not st.session_state.chat:
    with ui.card("quick"):
        ui.card_title("What should we work on?", "Type a topic, then pick what you need.")
        topic = st.text_input("Topic", placeholder="e.g. personal branding for freelancers",
                              label_visibility="collapsed", disabled=not ready)
        cols = st.columns(len(QUICK))
        for col, (icon, label, desc, tmpl) in zip(cols, QUICK):
            with col:
                needs = "{topic}" in tmpl
                if st.button(label, icon=icon, width="stretch", key=f"q_{label}",
                             disabled=not ready or (needs and not topic.strip()),
                             type="primary" if label == "Write a post" else "secondary"):
                    st.session_state.pending_prompt = tmpl.format(topic=topic.strip())
                st.caption(desc)
    with st.expander("More things you can ask", icon=":material/tips_and_updates:"):
        st.markdown(
            "- “Why did my top 3 posts work? Write one more like them.”\n"
            "- “Revise draft #4 using my note.”\n"
            "- “Read my brand guide in Google Drive and write a post in that voice.”\n"
            "- “Turn this into a LinkedIn post: …(paste an article or notes)”\n"
            "- “What should I post this week to get more profile views?”")


def run(text: str):
    steps: list[str] = []

    def on_event(kind, data):
        if kind == "tool_call":
            args = json.dumps(data["input"], ensure_ascii=False)
            steps.append(f"`{data['name']}` {args[:100]}{'…' if len(args) > 100 else ''}")
        elif kind == "tool_result" and data["is_error"]:
            steps.append("Error: " + data["text"][:160])
        elif kind == "model_switch":
            steps.append(f"{ag.model_name(data['from'])} declined; continued with {ag.model_name(data['to'])}")

    st.session_state.chat.append({"role": "user", "content": text})
    before = review_queue.counts(uid())["pending"]
    bot = ag.LinkedInAgent(uid(), on_event=on_event)
    bot.messages = st.session_state.agent_messages
    try:
        answer = bot.ask(text)
        st.session_state.agent_messages = bot.messages
    except anthropic.AuthenticationError:
        answer = "The Claude API key isn't valid. Ask your admin to check ANTHROPIC_API_KEY."
    except anthropic.RateLimitError:
        answer = "Rate limited by the Claude API. Try again in a minute."
    except anthropic.APIConnectionError:
        answer = "Couldn't reach the Claude API. Check the internet connection."
    except anthropic.APIStatusError as e:
        answer = f"Claude API error {e.status_code}: {e.message}"
    new_drafts = review_queue.counts(uid())["pending"] - before
    st.session_state.chat.append({"role": "assistant", "content": answer, "steps": steps, "drafts": new_drafts})


for msg in st.session_state.chat:
    with st.chat_message(msg["role"], avatar=":material/person:" if msg["role"] == "user" else ":material/auto_awesome:"):
        st.markdown(msg["content"])
        if msg.get("drafts"):
            st.page_link("views/review.py", label=f"Review {msg['drafts']} new draft{'s' if msg['drafts'] > 1 else ''}",
                         icon=":material/fact_check:")
        if msg.get("steps"):
            with st.expander(f"How I got there · {len(msg['steps'])} steps"):
                for s in msg["steps"]:
                    st.markdown(s)

prompt = st.chat_input("Ask the LinkedIn agent…", disabled=not ready) or st.session_state.pop("pending_prompt", None)
if prompt and ready:
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(prompt)
    with st.chat_message("assistant", avatar=":material/auto_awesome:"), st.spinner("Studying your data and writing…"):
        run(prompt)
    st.rerun()

if st.session_state.chat:
    if st.button("New conversation", icon=":material/add_comment:", type="tertiary"):
        st.session_state.chat, st.session_state.agent_messages = [], []
        st.rerun()
