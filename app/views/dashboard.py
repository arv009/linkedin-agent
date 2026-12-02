"""Dashboard: this person's LinkedIn results, follower growth and what's in the queue."""
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from ui import flash, pct, show_flash, uid, user

from linkedin_agent import buffer_api, dataset, review_queue
from linkedin_agent.features import DAYS, TARGET, build_features

st.title("Dashboard")
st.caption(f"{user()['name']}'s LinkedIn performance")
show_flash()

real = dataset.real_posts(uid())
sample = real.empty
df = dataset.sample_posts() if sample else real

top = st.columns([3, 1.2])
with top[0]:
    if sample:
        st.warning("Showing **sample data**. Upload your LinkedIn exports in **Data & ML** or connect Buffer to see "
                   "your own numbers.")
        st.page_link("views/data.py", label="Upload your data", icon=":material/upload:")
    else:
        st.caption(f"{len(real)} posts in your dataset · sources: "
                   + ", ".join(f"{k} ({v})" for k, v in real["source"].value_counts().items()))
with top[1]:
    if buffer_api.configured(uid()) and st.button("Sync from Buffer", icon=":material/sync:", width="stretch"):
        with st.spinner("Pulling your LinkedIn posts and results from Buffer…"):
            try:
                flash(f"Pulled {buffer_api.sync_posts(uid())} posts from Buffer.")
            except buffer_api.BufferError as e:
                flash(str(e), "error")
        st.rerun()

feats = build_features(df) if not df.empty else df
if feats.empty:
    st.info("No posts with impressions yet.")
    st.stop()
feats["interactions"] = feats[["likes", "comments", "shares", "clicks", "saves"]].fillna(0).sum(axis=1)

# ---------- KPIs (last 30 days vs the 30 before) ----------
end = feats["posted_at"].max() if sample else pd.Timestamp.now()
cur = feats[feats["posted_at"] > end - timedelta(days=30)]
prev = feats[(feats["posted_at"] <= end - timedelta(days=30)) & (feats["posted_at"] > end - timedelta(days=60))]


def delta(a, b):
    return f"{(a - b) / b:+.0%} vs prior 30d" if b else None


fol = dataset.followers(uid())
k = st.columns(5)
k[0].metric("Posts (30d)", len(cur), delta(len(cur), len(prev)))
k[1].metric("Impressions (30d)", f"{int(cur['impressions'].sum()):,}",
            delta(cur["impressions"].sum(), prev["impressions"].sum()))
k[2].metric("Interactions (30d)", f"{int(cur['interactions'].sum()):,}",
            delta(cur["interactions"].sum(), prev["interactions"].sum()))
k[3].metric("Avg engagement rate", pct(cur[TARGET].mean()) if len(cur) else "–",
            help="(reactions + comments + reposts + clicks + saves) / impressions")
if not fol.empty:
    gain = fol["total"].iloc[-1] - fol[fol["day"] >= fol["day"].max() - timedelta(days=30)]["total"].iloc[0]
    k[4].metric("Followers", f"{int(fol['total'].iloc[-1]):,}", f"{int(gain):+,} in 30d")
else:
    k[4].metric("Followers", "–", help="Upload a LinkedIn Followers export or add today's number below.")

# ---------- charts ----------
left, right = st.columns([3, 2])
with left:
    st.markdown("**Impressions and engagement per week**")
    weekly = feats.set_index("posted_at").resample("W").agg({"impressions": "sum", TARGET: "mean"}).reset_index().tail(26)
    base = alt.Chart(weekly).encode(x=alt.X("posted_at:T", title=None))
    chart = alt.layer(
        base.mark_bar(opacity=0.55, color="#2149C9").encode(y=alt.Y("impressions:Q", title="Impressions")),
        base.mark_line(point=True, color="#F1C21B").encode(
            y=alt.Y(f"{TARGET}:Q", title="Engagement rate", axis=alt.Axis(format="%"))),
    ).resolve_scale(y="independent")
    st.altair_chart(chart, width="stretch")
with right:
    st.markdown("**Engagement rate by format**")
    by = feats.groupby("media_type")[TARGET].agg(["mean", "size"]).reset_index()
    st.altair_chart(alt.Chart(by).mark_bar(color="#050D31").encode(
        x=alt.X("mean:Q", title="Avg engagement rate", axis=alt.Axis(format="%")),
        y=alt.Y("media_type:N", sort="-x", title=None),
        tooltip=["media_type", alt.Tooltip("mean:Q", format=".2%"), alt.Tooltip("size:Q", title="posts")]),
        width="stretch")

left, right = st.columns([3, 2])
with left:
    st.markdown("**When your posts do best** (avg engagement rate)")
    known = feats[feats["time_of_day"] != "unknown"]
    heat = known.groupby(["day_of_week", "hour"])[TARGET].mean().reset_index()
    st.altair_chart(alt.Chart(heat).mark_rect().encode(
        x=alt.X("hour:O", title="Hour"), y=alt.Y("day_of_week:N", sort=DAYS, title=None),
        color=alt.Color(f"{TARGET}:Q", title="Eng. rate", scale=alt.Scale(scheme="blues")),
        tooltip=["day_of_week", "hour", alt.Tooltip(f"{TARGET}:Q", format=".2%")]), width="stretch")
with right:
    st.markdown("**Followers over time**")
    if len(fol) >= 2:
        st.altair_chart(alt.Chart(fol).mark_line(point=True, color="#2149C9").encode(
            x=alt.X("day:T", title=None), y=alt.Y("total:Q", title=None, scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("day:T"), alt.Tooltip("total:Q", format=",")]), width="stretch")
    else:
        st.caption("Upload a LinkedIn Followers export (Data & ML) or add your count below.")
    with st.popover("Add today's follower count", icon=":material/add:"):
        n = st.number_input("Total followers", min_value=0, step=1)
        d = st.date_input("Date", date.today())
        if st.button("Save", type="primary", disabled=not n):
            dataset.save_followers(uid(), n, d)
            flash("Follower count saved.")
            st.rerun()

# ---------- queue + top posts ----------
q = review_queue.counts(uid())
st.markdown("**Review Queue**")
c = st.columns(5)
for col, (s, label) in zip(c, [("pending", "Waiting for review"), ("approved", "Approved"),
                                ("scheduled", "Scheduled"), ("rejected", "Rejected"), ("failed", "Failed")]):
    col.metric(label, q[s])
if q["pending"]:
    st.page_link("views/review.py", label=f"Review {q['pending']} draft(s)", icon=":material/rate_review:")

st.markdown("**Top posts**")
best = feats.sort_values(TARGET, ascending=False).head(10)
st.dataframe(best[["posted_at", "media_type", "text", "impressions", "likes", "comments", "shares", TARGET]],
             hide_index=True, width="stretch",
             column_config={"posted_at": st.column_config.DatetimeColumn("Posted", format="MMM D, YYYY"),
                            "text": st.column_config.TextColumn("Post", width="large"),
                            TARGET: st.column_config.NumberColumn("Engagement rate", format="percent")})
