"""Data & ML: upload LinkedIn data, explore it, and train the model that guides the AI."""
import altair as alt
import pandas as pd
import streamlit as st
import ui
from ui import flash, pct, show_flash, uid

from linkedin_agent import buffer_api, dataset, drive, training, vault
from linkedin_agent.features import DAYS, TARGET

ui.header("Data & ML", "Your LinkedIn results power the dashboard, the analysis and the model that tells the AI what "
          "works for you. Only you can see your data.", eyebrow="Workspace")
show_flash()

real_n = dataset.counts(uid())["real"]
upload_tab, data_tab, analysis_tab, ml_tab = st.tabs(
    [":material/upload: Upload", f":material/table: Your data · {real_n}", ":material/bar_chart: Analysis",
     ":material/model_training: Machine learning"])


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
    progress = min(real_n / dataset.MIN_REAL, 1.0)
    note = (f"✓ {real_n} posts: the AI learns only from your results." if real_n >= dataset.MIN_REAL else
            f"{real_n} of {dataset.MIN_REAL} posts needed for the AI to learn only from your results.")
    st.html(f'<div class="muted">{note}</div><div class="progress"><div style="width:{progress * 100:.0f}%">'
            '</div></div>')

    left, right = st.columns([1.4, 1], gap="medium")
    with left, ui.card("upload_files"):
        ui.card_title("Upload files", "LinkedIn exports import automatically. Other CSV or Excel files: you match the "
                                      "columns next (needs at least a date and impressions).")
        files = st.file_uploader("Data files", type=["csv", "xlsx", "xls"], accept_multiple_files=True,
                                 label_visibility="collapsed")
        if st.button("Import", type="primary", disabled=not files, icon=":material/upload:", width="stretch"):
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
        with st.expander("How to export from LinkedIn", icon=":material/help:"):
            st.markdown("1. On LinkedIn, open your profile → **Analytics** (or your Page → **Analytics**).\n"
                        "2. Open **Content**, set the date range (e.g. past 365 days) → **Export**.\n"
                        "3. Do the same under **Followers** and **Demographics** for follower history and audience.\n"
                        "4. Upload the .xlsx files here. You can upload several at once.")
    with right:
        with ui.card("upload_drive"):
            ui.card_title("From Google Drive", "CSV, Excel and Google Sheets")
            if vault.connected(uid(), "google_drive"):
                q = st.text_input("Search Drive", placeholder="e.g. linkedin analytics", key="drive_q",
                                  label_visibility="collapsed")
                try:
                    found = drive.search(uid(), q, data_only=True, limit=20)
                except drive.DriveError as e:
                    st.error(str(e))
                    found = []
                labels = {f["id"]: f"{f['name']} · {f['modifiedTime'][:10]}" for f in found}
                pick = st.multiselect("Files", list(labels), format_func=labels.get, label_visibility="collapsed",
                                      placeholder="Choose files")
                if st.button("Import from Drive", disabled=not pick, width="stretch", icon=":material/add_to_drive:"):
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
            else:
                st.caption("Not connected.")
                st.page_link("views/connections.py", label="Connect Google Drive", icon=":material/link:")
        with ui.card("upload_buffer"):
            ui.card_title("From Buffer", "Your published posts and their results")
            if buffer_api.configured(uid()):
                if st.button("Pull from Buffer", icon=":material/sync:", width="stretch"):
                    with st.spinner("Pulling from Buffer…"):
                        try:
                            retrain_after(f"Pulled {buffer_api.sync_posts(uid())} posts from Buffer.")
                        except buffer_api.BufferError as e:
                            flash(str(e), "error")
                    st.rerun()
            else:
                st.caption("Not connected.")
                st.page_link("views/connections.py", label="Connect Buffer", icon=":material/link:")

    # Column matching for other tables
    for i, (name, data) in enumerate(list(st.session_state.get("to_map", []))):
        with ui.card(f"map_{i}"):
            ui.card_title(f"Match the columns in {name}",
                          "We guessed where we could. Date and impressions are required (*).")
            try:
                table = dataset.read_table(name, data)
            except dataset.DataError as e:
                st.error(str(e))
                st.session_state.to_map.pop(i)
                continue
            st.dataframe(table.head(5), width="stretch", hide_index=True)
            guess = {v: k for k, v in dataset.auto_map(table.columns).items()}
            options = ["(none)"] + list(table.columns)
            cols = st.columns(4)
            mapping = {}
            for j, std in enumerate(dataset.MAPPABLE):
                label = std.replace("_", " ").replace("posted at", "date posted").capitalize() + (
                    " *" if std in dataset.REQUIRED else "")
                cur = guess.get(std)
                pick = cols[j % 4].selectbox(label, options, index=options.index(cur) if cur in options else 0,
                                             key=f"map_{i}_{std}")
                if pick != "(none)":
                    mapping[pick] = std
            b = st.columns([1, 1, 4])
            if b[0].button("Import", key=f"map_go_{i}", type="primary", icon=":material/check:"):
                try:
                    std = dataset.apply_mapping(table, mapping, name)
                    total = dataset.add_posts(uid(), std)
                    dataset.save_upload(uid(), name, data)
                    st.session_state.to_map.pop(i)
                    retrain_after(f"Imported {len(std)} posts from {name} ({total} in your dataset).")
                    st.rerun()
                except dataset.DataError as e:
                    st.error(str(e))
            if b[1].button("Skip", key=f"map_skip_{i}", type="tertiary"):
                st.session_state.to_map.pop(i)
                st.rerun()

# ---------- Your data ----------
with data_tab:
    real = dataset.real_posts(uid())
    ui.kpis([{"label": "Your posts", "value": len(real), "accent": True},
             {"label": "Follower data points", "value": len(dataset.followers(uid()))},
             {"label": "Audience details", "value": len(dataset.audience(uid()))},
             {"label": "Files uploaded", "value": len(dataset.uploaded_files(uid()))}])
    if real.empty:
        ui.empty("No data yet", "Upload files in the Upload tab. Until then, analysis and the model use example data.")
    else:
        with ui.card("table"):
            st.dataframe(real.sort_values("posted_at", ascending=False), hide_index=True, width="stretch",
                         height=380, column_config={
                             "posted_at": st.column_config.DatetimeColumn("Posted", format="MMM D, YYYY"),
                             "text": st.column_config.TextColumn("Post", width="large")})
            b = st.columns([1.2, 2, 1, 1.6], vertical_alignment="bottom")
            b[0].download_button("Download CSV", real.to_csv(index=False), "linkedin_posts.csv", "text/csv",
                                 icon=":material/download:", width="stretch")
            src = b[1].selectbox("Remove the rows that came from", sorted(real["source"].unique()))
            if b[2].button("Remove", width="stretch"):
                n = dataset.delete_source(uid(), src)
                retrain_after(f"Removed {n} rows from {src}.")
                st.rerun()
            with b[3].popover("Delete all", icon=":material/delete_forever:", width="stretch"):
                st.write("This deletes all your posts, follower history and audience data. It can't be undone.")
                if st.button("Yes, delete everything", type="primary"):
                    dataset.clear(uid())
                    flash("All your data was deleted.", "info")
                    st.rerun()
    files = dataset.uploaded_files(uid())
    aud = dataset.audience(uid())
    if files or aud:
        c = st.columns(2)
        if files:
            with c[0], ui.card("files"):
                ui.card_title("Uploaded files")
                st.dataframe(pd.DataFrame(files), hide_index=True, width="stretch")
        if aud:
            with c[1], ui.card("aud"):
                ui.card_title("Your audience", "From LinkedIn Demographics")
                st.dataframe(pd.DataFrame(aud), hide_index=True, width="stretch")

# ---------- Analysis ----------
feats, mode = training.features_frame(uid())


def bar(col, sort=None, height=230, horizontal=False):
    g = feats.groupby(col)[TARGET].agg(["mean", "size"]).reset_index()
    g = g[g["size"] >= 3]
    g[col] = g[col].replace({"none": "text only"}).astype(str).str.replace("_", " ")
    tip = [col, alt.Tooltip("mean:Q", format=".2%", title="Engagement"), alt.Tooltip("size:Q", title="Posts")]
    if horizontal:
        return alt.Chart(g).mark_bar(color="#2149C9", cornerRadiusEnd=4).encode(
            y=alt.Y(f"{col}:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
            x=alt.X("mean:Q", title=None, axis=alt.Axis(format="%")), tooltip=tip).properties(height=height)
    return alt.Chart(g).mark_bar(color="#2149C9", cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        x=alt.X(f"{col}:N", sort=sort or "-y", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("mean:Q", title=None, axis=alt.Axis(format="%")),
        tooltip=[col, alt.Tooltip("mean:Q", format=".2%", title="Engagement"), alt.Tooltip("size:Q", title="Posts")]
    ).properties(height=height)


with analysis_tab:
    if mode == "sample":
        st.info(f"Using example data plus your {real_n} posts. Upload at least {dataset.MIN_REAL} of your own to "
                "analyse only yours.", icon=":material/info:")
    if not feats.empty:
        by_day = feats.groupby("day_of_week")[TARGET].mean()
        by_topic = feats.groupby("topic")[TARGET].mean()
        ui.kpis([{"label": "Posts analysed", "value": len(feats)},
                 {"label": "Median impressions", "value": f"{feats['impressions'].median():,.0f}"},
                 {"label": "Avg engagement rate", "value": pct(feats[TARGET].mean()), "accent": True},
                 {"label": "Best day", "value": by_day.idxmax()},
                 {"label": "Best topic", "value": by_topic.idxmax().replace("_", " ")}])
        c = st.columns(2)
        with c[0], ui.card("a_topic"):
            ui.card_title("By topic", "Average engagement rate")
            st.altair_chart(bar("topic", horizontal=True), width="stretch")
        with c[1], ui.card("a_format"):
            ui.card_title("By format", "Average engagement rate")
            st.altair_chart(bar("media_type"), width="stretch")
        c = st.columns(2)
        with c[0], ui.card("a_day"):
            ui.card_title("By weekday", "Average engagement rate")
            st.altair_chart(bar("day_of_week", sort=DAYS), width="stretch")
        with c[1], ui.card("a_tone"):
            ui.card_title("By tone", "Average engagement rate")
            st.altair_chart(bar("tone"), width="stretch")
        c = st.columns(2)
        with c[0], ui.card("a_len"):
            ui.card_title("Post length vs engagement", "Each dot is a post")
            st.altair_chart(alt.Chart(feats).mark_circle(opacity=0.55, size=45).encode(
                x=alt.X("word_count:Q", title="Words"),
                y=alt.Y(f"{TARGET}:Q", title=None, axis=alt.Axis(format="%")),
                color=alt.Color("media_type:N", title="Format"),
                tooltip=["word_count", alt.Tooltip(f"{TARGET}:Q", format=".2%")]).properties(height=260),
                width="stretch")
        with c[1], ui.card("a_corr"):
            ui.card_title("What moves engagement", "Correlation with engagement rate (blue = higher)")
            num = {"word_count": "Words", "hashtag_count": "Hashtags", "emoji_count": "Emojis",
                   "has_question": "Asks a question", "has_link": "Has a link", "has_cta": "Call to action",
                   "hour": "Hour posted", "is_weekend": "Weekend"}
            corr = feats[list(num) + [TARGET]].corr()[TARGET].drop(TARGET).rename(index=num).sort_values()
            corr = corr.reset_index()
            corr.columns = ["feature", "correlation"]
            st.altair_chart(alt.Chart(corr).mark_bar(cornerRadiusEnd=3).encode(
                x=alt.X("correlation:Q", title=None, scale=alt.Scale(domain=[-0.6, 0.6])),
                y=alt.Y("feature:N", sort="-x", title=None),
                color=alt.condition("datum.correlation > 0", alt.value("#2149C9"), alt.value("#E06C5A")),
                tooltip=["feature", alt.Tooltip("correlation:Q", format=".2f")]).properties(height=260),
                width="stretch")
        with st.expander("Summary statistics", icon=":material/functions:"):
            st.dataframe(feats[["impressions", "likes", "comments", "shares", "word_count", "hashtag_count",
                                TARGET]].describe().round(3), width="stretch")

# ---------- Machine learning ----------
with ml_tab:
    meta = training.status(uid())
    head = st.columns([3, 1.2], vertical_alignment="center")
    head[0].caption("Linear, random forest and gradient boosting models are compared on your newest posts; the best "
                    "one predicts engagement, ranks the AI's drafts and suggests posting times.")
    if head[1].button("Retrain now", type="primary", icon=":material/model_training:", width="stretch"):
        with st.spinner("Training…"):
            try:
                meta = training.retrain(uid())
                flash(f"Trained on {meta['rows_used']} posts. Best: {meta['best_model']}.")
            except ValueError as e:
                flash(str(e), "error")
        st.rerun()
    if not meta:
        ui.empty("No model yet", "Click Retrain now to train one.")
    else:
        sp = meta["metrics"].get("Spearman", 0)
        ui.kpis([{"label": "Best model", "value": meta["best_model"].replace(" (linear)", ""), "accent": True,
                  "delta": f"Trained {ui.fmt_time(meta['trained_at'])}"},
                 {"label": "Trained on", "value": f"{meta['rows_used']} posts",
                  "delta": "your data" if meta["mode"] == "real" else "includes example data"},
                 {"label": "Ranking quality", "value": f"{sp:.2f}",
                  **ui.trend(sp, meta["baseline"].get("Spearman", 0) or 0.0001, "vs simple average")},
                 {"label": "Average error", "value": pct(meta["metrics"].get("MAE")), "delta": "engagement rate"}])
        c = st.columns([1.1, 1])
        with c[0], ui.card("ml_try"):
            ui.card_title("Try a post", "See how it's likely to do and when to post it")
            with st.form("predict", border=False):
                text = st.text_area("Post text", height=150, label_visibility="collapsed",
                                    placeholder="Paste a post you're thinking about…")
                mt = st.segmented_control("Format", ["none", "image", "carousel", "video"], default="none",
                                          format_func=lambda x: "text only" if x == "none" else x)
                go = st.form_submit_button("Predict", type="primary", icon=":material/insights:")
            if go and text.strip():
                score = training.score(uid(), [{"text": text, "media_type": mt or "none"}]).iloc[0]
                rate = score["predicted_engagement_rate"]
                ui.kpis([{"label": "Predicted engagement", "value": pct(rate), "accent": True,
                          **ui.trend(rate, feats[TARGET].mean(), "vs your average")}])
                slots = training.best_times(uid(), text, mt or "none")
                st.markdown("**Best times:** " + " · ".join(
                    f"{r.day_of_week} {(int(r.hour) - 1) % 12 + 1} {'AM' if int(r.hour) < 12 else 'PM'}"
                    for r in slots.itertuples()))
        with c[1], ui.card("ml_imp"):
            ui.card_title("What drives engagement", "How much each signal matters to the model")
            imp = training.importance(uid())
            if imp is not None:
                d = imp.reset_index()
                d.columns = ["feature", "importance"]
                d = d[(d["feature"] != "platform") & (d["importance"] > 0)]  # platform is always LinkedIn here
                d["feature"] = d["feature"].str.replace("_", " ").str.capitalize()
                st.altair_chart(alt.Chart(d.head(10)).mark_bar(color="#F1C21B", cornerRadiusEnd=3).encode(
                    x=alt.X("importance:Q", title=None, axis=None), y=alt.Y("feature:N", sort="-x", title=None),
                    tooltip=["feature"])
                    .properties(height=300), width="stretch")
        with ui.card("ml_cmp"):
            ui.card_title("Model comparison", "Tested on your newest posts. Lower error and higher ranking are better.")
            cmp_ = training.comparison(uid())
            if cmp_ is not None:
                st.dataframe(cmp_.round(4), width="stretch", column_config={
                    "MAE": st.column_config.NumberColumn("Avg error", format="percent"),
                    "R2": st.column_config.NumberColumn("R²", format="%.3f"),
                    "Spearman": st.column_config.NumberColumn("Ranking quality", format="%.3f")})
        with st.expander("What the AI is told before writing", icon=":material/auto_awesome:"):
            st.code(training.insights(uid()), language=None)
