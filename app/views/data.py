"""Data & ML: upload LinkedIn data, explore it, and train the model that guides the AI."""
import altair as alt
import pandas as pd
import streamlit as st
from ui import flash, pct, show_flash, uid

from linkedin_agent import buffer_api, dataset, drive, training, vault
from linkedin_agent.features import DAYS, TARGET, build_features

st.title("Data & ML")
st.caption("Upload your LinkedIn data. It's used for the dashboard, the analysis below, and the machine-learning "
           "model that tells the AI what works for you. Only you can see your data.")
show_flash()

upload_tab, data_tab, analysis_tab, ml_tab = st.tabs(["Upload", "Your data", "Analysis", "Machine learning"])


def retrain_after(msg: str):
    try:
        meta = training.retrain(uid())
        msg += f" Model retrained on {meta['rows_used']} posts ({meta['mode']} data)."
    except ValueError as e:
        msg += f" Not retrained yet: {e}"
    flash(msg)


def import_file(name: str, data: bytes):
    """LinkedIn exports import straight away; other tables go to the column-matching step."""
    if dataset.is_linkedin_export(name, data):
        res = dataset.import_linkedin_export(uid(), name, data)
        parts = [f"{res['posts']} posts"]
        if res["followers"]:
            parts.append(f"{res['followers']:,} followers (with history)")
        if res["audience"]:
            parts.append(f"{res['audience']} audience details")
        return "LinkedIn export: " + ", ".join(parts)
    st.session_state.setdefault("to_map", []).append((name, data))
    return None


# ---------- Upload ----------
with upload_tab:
    st.markdown("##### From your computer")
    st.caption("**LinkedIn exports** (Analytics > Content / Followers / Demographics > Export, .xlsx) import "
               "automatically. **Any other CSV or Excel** with one row per post (from Buffer, Shield, Taplio, a "
               "spreadsheet…) works too: you'll match its columns next. It needs at least a date and impressions.")
    files = st.file_uploader("Data files", type=["csv", "xlsx", "xls"], accept_multiple_files=True,
                             label_visibility="collapsed")
    if st.button("Import files", type="primary", disabled=not files, icon=":material/upload:"):
        msgs = []
        for f in files:
            try:
                m = import_file(f.name, f.getvalue())
                if m:
                    msgs.append(f"{f.name}: {m}")
            except dataset.DataError as e:
                st.error(str(e))
        if msgs:
            retrain_after(" · ".join(msgs) + ".")
        st.rerun()

    if vault.connected(uid(), "google_drive"):
        st.markdown("##### From Google Drive")
        q = st.text_input("Search your Drive for data files (CSV, Excel, Google Sheets)", key="drive_q")
        try:
            found = drive.search(uid(), q, data_only=True, limit=20)
        except drive.DriveError as e:
            st.error(str(e))
            found = []
        if found:
            labels = {f["id"]: f"{f['name']} · {f['modifiedTime'][:10]}" for f in found}
            pick = st.multiselect("Files", list(labels), format_func=labels.get)
            if st.button("Import from Drive", disabled=not pick):
                msgs = []
                with st.spinner("Downloading…"):
                    for fid in pick:
                        try:
                            name, data = drive.download(uid(), fid)
                            m = import_file(name, data)
                            if m:
                                msgs.append(f"{name}: {m}")
                        except (drive.DriveError, dataset.DataError) as e:
                            st.error(str(e))
                if msgs:
                    retrain_after(" · ".join(msgs) + ".")
                st.rerun()
        elif q:
            st.caption("No data files found.")
    else:
        st.caption("Connect Google Drive on the Connections page to import files from Drive.")

    if buffer_api.configured(uid()):
        st.markdown("##### From Buffer")
        if st.button("Pull my published LinkedIn posts from Buffer", icon=":material/sync:"):
            with st.spinner("Pulling from Buffer…"):
                try:
                    retrain_after(f"Pulled {buffer_api.sync_posts(uid())} posts from Buffer.")
                except buffer_api.BufferError as e:
                    flash(str(e), "error")
            st.rerun()

    # Column matching for generic tables
    for i, (name, data) in enumerate(list(st.session_state.get("to_map", []))):
        with st.container(border=True):
            st.markdown(f"**Match the columns in {name}**")
            try:
                table = dataset.read_table(name, data)
            except dataset.DataError as e:
                st.error(str(e))
                st.session_state.to_map.pop(i)
                continue
            st.dataframe(table.head(5), width="stretch")
            guess = dataset.auto_map(table.columns)
            reverse = {v: k for k, v in guess.items()}
            options = ["(none)"] + list(table.columns)
            cols = st.columns(4)
            mapping = {}
            for j, std in enumerate(dataset.MAPPABLE):
                label = std.replace("_", " ") + (" *" if std in dataset.REQUIRED else "")
                current = reverse.get(std)
                pick = cols[j % 4].selectbox(label, options, index=options.index(current) if current in options else 0,
                                             key=f"map_{i}_{std}")
                if pick != "(none)":
                    mapping[pick] = std
            b = st.columns([1, 1, 4])
            if b[0].button("Import", key=f"map_go_{i}", type="primary"):
                try:
                    std = dataset.apply_mapping(table, mapping, name)
                    total = dataset.add_posts(uid(), std)
                    dataset.save_upload(uid(), name, data)
                    st.session_state.to_map.pop(i)
                    retrain_after(f"Imported {len(std)} posts from {name} ({total} in your dataset).")
                    st.rerun()
                except dataset.DataError as e:
                    st.error(str(e))
            if b[1].button("Skip", key=f"map_skip_{i}"):
                st.session_state.to_map.pop(i)
                st.rerun()

# ---------- Your data ----------
with data_tab:
    real = dataset.real_posts(uid())
    c = st.columns(3)
    c[0].metric("Your posts", len(real))
    c[1].metric("Follower data points", len(dataset.followers(uid())))
    c[2].metric("Audience details", len(dataset.audience(uid())))
    if real.empty:
        st.info("No data yet. Upload files in the Upload tab. Until then, analysis and the model use sample data.")
    else:
        st.dataframe(real.sort_values("posted_at", ascending=False), hide_index=True, width="stretch",
                     column_config={"posted_at": st.column_config.DatetimeColumn("Posted", format="MMM D, YYYY")})
        b = st.columns([1.2, 2, 1, 2])
        b[0].download_button("Download CSV", real.to_csv(index=False), "linkedin_posts.csv", "text/csv",
                             icon=":material/download:")
        sources = sorted(real["source"].unique())
        src = b[1].selectbox("Remove rows from", sources, label_visibility="collapsed")
        if b[2].button("Remove"):
            n = dataset.delete_source(uid(), src)
            retrain_after(f"Removed {n} rows from {src}.")
            st.rerun()
        with b[3].popover("Delete all my data", icon=":material/delete_forever:"):
            st.write("This deletes all your posts, follower history and audience data. It can't be undone.")
            if st.button("Yes, delete everything", type="primary"):
                dataset.clear(uid())
                flash("All your data was deleted.", "info")
                st.rerun()
    files = dataset.uploaded_files(uid())
    if files:
        with st.expander(f"Uploaded files ({len(files)})"):
            st.dataframe(pd.DataFrame(files), hide_index=True, width="stretch")
    aud = dataset.audience(uid())
    if aud:
        with st.expander("Audience (from LinkedIn)"):
            st.dataframe(pd.DataFrame(aud), hide_index=True, width="stretch")

# ---------- Analysis ----------
feats, mode = training.features_frame(uid())
with analysis_tab:
    if mode == "sample":
        st.warning(f"Using sample data plus your {len(dataset.real_posts(uid()))} posts. Upload at least "
                   f"{dataset.MIN_REAL} of your own to analyse only yours.")
    if feats.empty:
        st.stop()
    k = st.columns(4)
    k[0].metric("Posts analysed", len(feats))
    k[1].metric("Median impressions", f"{feats['impressions'].median():,.0f}")
    k[2].metric("Avg engagement rate", pct(feats[TARGET].mean()))
    k[3].metric("Best day", feats.groupby("day_of_week")[TARGET].mean().idxmax())

    def bar(col, title, sort=None):
        g = feats.groupby(col)[TARGET].agg(["mean", "size"]).reset_index()
        g = g[g["size"] >= 3]
        return alt.Chart(g, title=title).mark_bar(color="#050D31").encode(
            x=alt.X(f"{col}:N", sort=sort or "-y", title=None),
            y=alt.Y("mean:Q", title="Avg engagement rate", axis=alt.Axis(format="%")),
            tooltip=[col, alt.Tooltip("mean:Q", format=".2%"), alt.Tooltip("size:Q", title="posts")])

    l, r = st.columns(2)
    l.altair_chart(bar("topic", "By topic"), width="stretch")
    r.altair_chart(bar("media_type", "By format"), width="stretch")
    l, r = st.columns(2)
    l.altair_chart(bar("day_of_week", "By weekday", sort=DAYS), width="stretch")
    r.altair_chart(bar("tone", "By tone"), width="stretch")

    l, r = st.columns(2)
    with l:
        st.markdown("**Post length vs engagement**")
        st.altair_chart(alt.Chart(feats).mark_circle(opacity=0.5).encode(
            x=alt.X("word_count:Q", title="Words"), y=alt.Y(f"{TARGET}:Q", title="Engagement rate",
                                                          axis=alt.Axis(format="%")),
            color=alt.Color("media_type:N", title="Format"), tooltip=["word_count", alt.Tooltip(f"{TARGET}:Q", format=".2%")]),
            width="stretch")
    with r:
        st.markdown("**What goes together** (correlation with engagement rate)")
        num = ["word_count", "hashtag_count", "emoji_count", "has_question", "has_link", "has_cta", "hour",
               "is_weekend", "impressions"]
        corr = feats[num + [TARGET]].corr()[TARGET].drop(TARGET).sort_values().reset_index()
        corr.columns = ["feature", "correlation"]
        st.altair_chart(alt.Chart(corr).mark_bar().encode(
            x=alt.X("correlation:Q", scale=alt.Scale(domain=[-1, 1])), y=alt.Y("feature:N", sort="-x", title=None),
            color=alt.condition("datum.correlation > 0", alt.value("#2149C9"), alt.value("#C0392B"))),
            width="stretch")
    with st.expander("Summary statistics"):
        st.dataframe(feats[["impressions", "likes", "comments", "shares", "word_count", "hashtag_count", TARGET]]
                     .describe().round(3), width="stretch")

# ---------- Machine learning ----------
with ml_tab:
    meta = training.status(uid())
    st.caption("Several models (linear, random forest, gradient boosting) are compared on your newest posts and "
               "the best one is kept. It predicts a post's engagement rate, ranks the AI's drafts and suggests "
               "posting times.")
    if st.button("Train / retrain now", type="primary", icon=":material/model_training:"):
        with st.spinner("Training…"):
            try:
                meta = training.retrain(uid())
                flash(f"Trained on {meta['rows_used']} posts. Best: {meta['best_model']}.")
            except ValueError as e:
                flash(str(e), "error")
        st.rerun()
    if meta:
        c = st.columns(4)
        c[0].metric("Best model", meta["best_model"])
        c[1].metric("Data", f"{meta['rows_used']} posts", meta["mode"], delta_color="off")
        sp = meta["metrics"].get("Spearman", 0)
        c[2].metric("Ranking quality", f"{sp:.2f}", f"{sp - meta['baseline'].get('Spearman', 0):+.2f} vs baseline",
                    help="Spearman correlation between predicted and real engagement on held-out newest posts "
                         "(1.0 = perfect order).")
        c[3].metric("Avg error", pct(meta["metrics"].get("MAE")), help="Mean absolute error in engagement rate")
        st.caption(f"Trained {meta['trained_at'][:16].replace('T', ' ')} UTC")
        l, r = st.columns(2)
        with l:
            st.markdown("**Model comparison**")
            st.dataframe(training.comparison(uid()).round(4), width="stretch")
        with r:
            imp = training.importance(uid())
            if imp is not None:
                st.markdown("**What drives engagement** (feature importance)")
                d = imp.reset_index()
                d.columns = ["feature", "importance"]
                st.altair_chart(alt.Chart(d).mark_bar(color="#F1C21B").encode(
                    x="importance:Q", y=alt.Y("feature:N", sort="-x", title=None)), width="stretch")
        with st.expander("What the AI is told before writing"):
            st.code(training.insights(uid()), language=None)

        st.markdown("##### Try a post")
        with st.form("predict"):
            text = st.text_area("Post text", height=140)
            mt = st.selectbox("Format", ["none", "image", "carousel", "video"])
            if st.form_submit_button("Predict") and text.strip():
                score = training.score(uid(), [{"text": text, "media_type": mt}]).iloc[0]
                st.metric("Predicted engagement rate", pct(score["predicted_engagement_rate"]),
                          f"{score['predicted_engagement_rate'] / feats[TARGET].mean() - 1:+.0%} vs your average")
                slots = training.best_times(uid(), text, mt)
                st.markdown("Best times: " + ", ".join(f"{r.day_of_week} {int(r.hour):02d}:00"
                                                       for r in slots.itertuples()))
    else:
        st.info("No model yet. Click **Train / retrain now**.")
