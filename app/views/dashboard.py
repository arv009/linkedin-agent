"""Dashboard: this person's LinkedIn results, follower growth, what's in the queue, and what to do next."""
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
import ui
from ui import flash, pct, show_flash, uid, user

from linkedin_agent import brand, buffer_api, dataset, review_queue
from linkedin_agent.features import DAYS, TARGET, build_features

first_name = user()["name"].split()[0]
ui.header(f"{ui.greeting()}, {first_name}", "Here's how your LinkedIn is doing and what needs your attention.",
          eyebrow="Dashboard")
show_flash()

real = dataset.real_posts(uid())
sample = real.empty
df = dataset.sample_posts() if sample else real
q = review_queue.counts(uid())
has_buffer = buffer_api.configured(uid())

# ---------- getting started (until everything is done) ----------
setup = [
    {"title": "Set up your brand kit", "sub": "Logo, colors, fonts", "done": brand.is_set_up(uid())},
    {"title": "Upload your LinkedIn data", "sub": "Data & ML → Upload", "done": not sample},
    {"title": "Connect Buffer", "sub": "Connections → Buffer", "done": has_buffer},
    {"title": "Create your first post", "sub": "AI Marketing", "done": sum(q.values()) > 0},
    {"title": "Schedule a post", "sub": "Review Queue → Approved", "done": q["scheduled"] > 0},
]
if not all(s["done"] for s in setup) and not st.session_state.get("hide_setup"):
    with ui.card("setup"):
        top = st.columns([5, 1])
        with top[0]:
            ui.card_title("Get set up", "Five steps to your first scheduled post.")
        if top[1].button("Hide", type="tertiary", key="hide_setup_btn"):
            st.session_state.hide_setup = True
            st.rerun()
        ui.steps(setup)
        links = st.columns(5)
        links[0].page_link("views/brand_kit.py", label="Brand kit", icon=":material/palette:")
        links[1].page_link("views/data.py", label="Upload data", icon=":material/upload:")
        links[2].page_link("views/connections.py", label="Connect Buffer", icon=":material/link:")
        links[3].page_link("views/ai_marketing.py", label="Write with AI", icon=":material/auto_awesome:")
        links[4].page_link("views/review.py", label="Open queue", icon=":material/fact_check:")

if sample:
    st.info("These charts use **example data** until you upload your own LinkedIn results.", icon=":material/info:")

feats = build_features(df) if not df.empty else df
if feats.empty:
    ui.empty("No posts with impressions yet", "Upload your LinkedIn exports in Data & ML to see your results.")
    st.stop()
feats["interactions"] = feats[["likes", "comments", "shares", "clicks", "saves"]].fillna(0).sum(axis=1)

# ---------- KPIs: last 30 days vs the 30 before ----------
end = feats["posted_at"].max() if sample else pd.Timestamp.now()
cur = feats[feats["posted_at"] > end - timedelta(days=30)]
prev = feats[(feats["posted_at"] <= end - timedelta(days=30)) & (feats["posted_at"] > end - timedelta(days=60))]
fol = dataset.followers(uid())
tiles = [
    {"label": "Posts · 30 days", "value": len(cur), **ui.trend(len(cur), len(prev))},
    {"label": "Impressions · 30 days", "value": f"{int(cur['impressions'].sum()):,}",
     **ui.trend(cur["impressions"].sum(), prev["impressions"].sum())},
    {"label": "Interactions · 30 days", "value": f"{int(cur['interactions'].sum()):,}",
     **ui.trend(cur["interactions"].sum(), prev["interactions"].sum())},
    {"label": "Avg engagement rate", "value": pct(cur[TARGET].mean()) if len(cur) else "–",
     **ui.trend(cur[TARGET].mean(), prev[TARGET].mean())},
]
if not fol.empty:
    base = fol[fol["day"] >= fol["day"].max() - timedelta(days=30)]["total"].iloc[0]
    gain = int(fol["total"].iloc[-1] - base)
    tiles.append({"label": "Followers", "value": f"{int(fol['total'].iloc[-1]):,}", "delta": f"{gain:+,} in 30 days",
                  "trend": "up" if gain > 0 else "flat", "accent": True})
else:
    tiles.append({"label": "Followers", "value": "–", "delta": "Add your count below", "accent": True})
ui.kpis(tiles)

# ---------- needs attention ----------
if q["pending"] or q["failed"] or q["approved"]:
    with ui.card("attention"):
        c = st.columns([3, 1.2], vertical_alignment="center")
        parts = []
        if q["pending"]:
            parts.append(f"**{q['pending']}** draft{'s' if q['pending'] != 1 else ''} waiting for your review")
        if q["approved"]:
            parts.append(f"**{q['approved']}** approved, not scheduled yet")
        if q["failed"]:
            parts.append(f"**{q['failed']}** failed to schedule")
        c[0].markdown(":material/notifications_active: " + " · ".join(parts))
        c[1].page_link("views/review.py", label="Open Review Queue", icon=":material/arrow_forward:")

# ---------- charts ----------
left, right = st.columns([3, 2])
with left, ui.card("weekly"):
    ui.card_title("Weekly impressions and engagement", "Bars: impressions · line: average engagement rate")
    weekly = (feats.set_index("posted_at").resample("W")
              .agg({"impressions": "sum", TARGET: "mean"}).reset_index().tail(26))
    base = alt.Chart(weekly).encode(x=alt.X("posted_at:T", title=None, axis=alt.Axis(format="%b %d")))
    chart = alt.layer(
        base.mark_bar(opacity=0.85, color="#C9D7FB", cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
            y=alt.Y("impressions:Q", title="Impressions"),
            tooltip=[alt.Tooltip("posted_at:T", title="Week of", format="%b %d"),
                     alt.Tooltip("impressions:Q", format=",")]),
        base.transform_filter(f"isValid(datum.{TARGET})").mark_line(point=True, color="#2149C9", strokeWidth=2.5)
        .encode(y=alt.Y(f"{TARGET}:Q", title="Engagement rate", axis=alt.Axis(format="%")),
                tooltip=[alt.Tooltip("posted_at:T", title="Week of", format="%b %d"),
                         alt.Tooltip(f"{TARGET}:Q", title="Engagement", format=".2%")]),
    ).resolve_scale(y="independent").properties(height=300)
    st.altair_chart(chart, width="stretch")
with right, ui.card("format"):
    ui.card_title("What format works best", "Average engagement rate")
    by = feats.groupby("media_type")[TARGET].agg(["mean", "size"]).reset_index()
    by["label"] = by["media_type"].replace({"none": "text only"})
    st.altair_chart(alt.Chart(by).mark_bar(color="#050D31", cornerRadiusEnd=4).encode(
        x=alt.X("mean:Q", title=None, axis=alt.Axis(format="%")),
        y=alt.Y("label:N", sort="-x", title=None),
        tooltip=[alt.Tooltip("label:N", title="Format"), alt.Tooltip("mean:Q", format=".2%", title="Engagement"),
                 alt.Tooltip("size:Q", title="Posts")]).properties(height=300), width="stretch")

left, right = st.columns([3, 2])
with left, ui.card("heat"):
    ui.card_title("When your posts do best", "Average engagement rate by day and hour")
    known = feats[feats["time_of_day"] != "unknown"]
    heat = known.groupby(["day_of_week", "hour"])[TARGET].mean().reset_index()
    st.altair_chart(alt.Chart(heat).mark_rect(cornerRadius=3).encode(
        x=alt.X("hour:O", title="Hour of day"), y=alt.Y("day_of_week:N", sort=DAYS, title=None),
        color=alt.Color(f"{TARGET}:Q", title=None, legend=alt.Legend(format="%")),
        tooltip=["day_of_week", "hour", alt.Tooltip(f"{TARGET}:Q", format=".2%", title="Engagement")])
        .properties(height=260), width="stretch")
with right, ui.card("followers"):
    top = st.columns([2.2, 1], vertical_alignment="center")
    with top[0]:
        ui.card_title("Followers", "From LinkedIn exports or your own entries")
    with top[1].popover("Add", icon=":material/add:", width="stretch"):
        n = st.number_input("Total followers today", min_value=0, step=1)
        d = st.date_input("Date", date.today())
        if st.button("Save", type="primary", disabled=not n):
            dataset.save_followers(uid(), n, d)
            flash("Follower count saved.")
            st.rerun()
    if len(fol) >= 2:
        st.altair_chart(alt.Chart(fol).mark_area(
            line={"color": "#2149C9", "strokeWidth": 2.5},
            color=alt.Gradient(gradient="linear", stops=[alt.GradientStop(color="#FFFFFF", offset=0),
                                                         alt.GradientStop(color="#C9D7FB", offset=1)],
                               x1=1, x2=1, y1=1, y2=0)).encode(
            x=alt.X("day:T", title=None, axis=alt.Axis(format="%b %d")),
            y=alt.Y("total:Q", title=None, scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("day:T", title="Date"), alt.Tooltip("total:Q", format=",", title="Followers")])
            .properties(height=228), width="stretch")
    else:
        ui.empty("No follower history yet", "Upload a LinkedIn Followers export, or add today's count.")

# ---------- top posts ----------
with ui.card("top"):
    ui.card_title("Your top posts", "Highest engagement rate")
    best = feats.sort_values(TARGET, ascending=False).head(8).copy()
    best["media_type"] = best["media_type"].replace({"none": "text only"})
    st.dataframe(best[["posted_at", "text", "media_type", "impressions", "interactions", TARGET]],
                 hide_index=True, width="stretch",
                 column_config={"posted_at": st.column_config.DatetimeColumn("Posted", format="MMM D, YYYY"),
                                "text": st.column_config.TextColumn("Post", width="large"),
                                "media_type": st.column_config.TextColumn("Format"),
                                "impressions": st.column_config.NumberColumn("Impressions", format="localized"),
                                "interactions": st.column_config.NumberColumn("Interactions", format="localized"),
                                TARGET: st.column_config.ProgressColumn(
                                    "Engagement", format="percent", min_value=0,
                                    max_value=float(max(best[TARGET].max(), 0.01)))})

if has_buffer:
    if st.button("Sync latest results from Buffer", icon=":material/sync:", type="tertiary"):
        with st.spinner("Pulling your LinkedIn posts and results from Buffer…"):
            try:
                flash(f"Pulled {buffer_api.sync_posts(uid())} posts from Buffer.")
            except buffer_api.BufferError as e:
                flash(str(e), "error")
        st.rerun()
