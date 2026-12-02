"""AI Marketing: chat with the LinkedIn agent. It writes posts from your data and sends them to the Review Queue."""
import json

import anthropic
import streamlit as st
from ui import uid

from linkedin_agent import agent as ag
from linkedin_agent import dataset, vault

st.title("AI Marketing")
st.caption("Your LinkedIn writing and strategy assistant. It learns from your data (Data & ML) and puts every post "
           "in the Review Queue for you to approve.")

if not ag.configured():
    st.warning("The AI needs a Claude API key. Ask your admin to add **ANTHROPIC_API_KEY** to the app's settings.")
    st.stop()

st.session_state.setdefault("chat", [])
st.session_state.setdefault("agent_messages", [])

real = dataset.counts(uid())["real"]
c = st.columns(3)
c[0].caption(f"Model: {ag.model_name(ag.MODEL)} (steps up if needed)")
c[1].caption(f"Learning from: {'your ' + str(real) + ' posts' if real >= dataset.MIN_REAL else 'sample data + ' + str(real) + ' of yours'}")
c[2].caption("Google Drive: " + ("connected" if vault.connected(uid(), "google_drive") else "not connected"))

QUICK = {
    "Write a post": "Write a LinkedIn post about {topic}.",
    "Carousel": "Make a LinkedIn carousel (step-by-step) about {topic}.",
    "Post ideas": "Give me 10 LinkedIn post ideas about {topic}, based on what works for my account.",
    "Weekly plan": "Plan my LinkedIn posts for next week (3 posts) around {topic}, with days and times from my data.",
    "What works?": "Analyse my LinkedIn data: what kinds of posts, formats and times work best, and what should I do more of?",
}

with st.container(border=True):
    cols = st.columns([2.2, 3])
    topic = cols[0].text_input("Topic or goal", placeholder="e.g. personal branding for freelancers")
    btns = cols[1].columns(len(QUICK))
    for b, (label, tmpl) in zip(btns, QUICK.items()):
        needs_topic = "{topic}" in tmpl
        if b.button(label, width="stretch", disabled=needs_topic and not topic.strip()):
            st.session_state.pending_prompt = tmpl.format(topic=topic.strip())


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
    st.session_state.chat.append({"role": "assistant", "content": answer, "steps": steps})


for msg in st.session_state.chat:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("steps"):
            with st.expander(f"{len(msg['steps'])} steps"):
                for s in msg["steps"]:
                    st.markdown(s)

if not st.session_state.chat:
    st.caption("Try: “Write a post about the 3 mistakes I see in LinkedIn profiles” · “Why did my best posts work?” · "
               "“Revise draft #4 using my note” · “Read my brand guide in Drive and write a post in that voice”")

prompt = st.chat_input("Ask the LinkedIn agent…") or st.session_state.pop("pending_prompt", None)
if prompt:
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"), st.spinner("Working on it…"):
        run(prompt)
    st.rerun()

if st.session_state.chat:
    c = st.columns([1, 1, 4])
    c[0].page_link("views/review.py", label="Open Review Queue", icon=":material/rate_review:")
    if c[1].button("Clear chat", icon=":material/delete_sweep:"):
        st.session_state.chat, st.session_state.agent_messages = [], []
        st.rerun()
