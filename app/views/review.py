"""Review Queue: edit, approve, design and schedule drafts. Nothing reaches LinkedIn without a click here."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st
from ui import flash, pct, show_flash, uid

from linkedin_agent import buffer_api, canva, graphics, image_host, review_queue, vault
from linkedin_agent.timeutil import now_local

st.title("Review Queue")
st.caption("Drafts from the AI (or you) wait here. Edit, approve, then schedule them to LinkedIn through Buffer.")
show_flash()

counts = review_queue.counts(uid())
tab_names = [f"To review ({counts['pending']})", f"Approved ({counts['approved'] + counts['failed']})",
             f"Scheduled ({counts['scheduled']})", f"Rejected ({counts['rejected']})"]
tabs = st.tabs(tab_names)
has_buffer = buffer_api.configured(uid())
has_canva = vault.connected(uid(), "canva")


def new_draft_form():
    with st.expander("Write a draft yourself", icon=":material/edit_note:"):
        with st.form("new_draft", clear_on_submit=True):
            text = st.text_area("LinkedIn post", height=180)
            layout = st.selectbox("Graphic", ["(text only)"] + graphics.LAYOUTS)
            headline = st.text_input("Graphic headline (if any)")
            if st.form_submit_button("Add to queue", type="primary") and text.strip():
                spec = {"layout": layout, "headline": headline or text.split("\n")[0][:60]} \
                    if layout != "(text only)" else None
                if spec and layout == "list":
                    spec["items"] = [line.strip("-• ").strip() for line in text.split("\n") if line.strip()][1:5]
                if spec and layout == "stat":
                    spec["label"] = "1"
                did = review_queue.add(uid(), text.strip(), spec)
                flash(f"Draft #{did} added.")
                st.rerun()


def show_images(d):
    paths = [p for p in (d["slide_paths"] or ([d["image_path"]] if d["image_path"] else [])) if Path(p).exists()]
    if not paths:
        return
    if len(paths) == 1:
        st.image(paths[0], width="stretch")
    else:
        cols = st.columns(min(len(paths), 4))
        for i, p in enumerate(paths):
            cols[i % len(cols)].image(p, caption=f"Slide {i + 1}", width="stretch")


def graphic_editor(d):
    spec = d["graphic_spec"]
    key = f"g{d['id']}"
    if not spec:
        if st.button("Add a graphic", key=f"{key}_add", icon=":material/image:"):
            review_queue.edit(uid(), d["id"], graphic_spec={"layout": "question",
                                                             "headline": d["text"].split("\n")[0][:60]})
            st.rerun()
        return
    with st.expander("Graphic plan", expanded=not d["image_path"]):
        if graphics.is_carousel(spec):
            raw = st.text_area("Carousel slides (JSON)", json.dumps(spec.get("slides", []), indent=2), height=220,
                               key=f"{key}_slides")
            new = None
            try:
                new = {**spec, "slides": graphics.clean_slides(json.loads(raw))}
            except (ValueError, json.JSONDecodeError) as e:
                st.error(str(e))
        else:
            c = st.columns(2)
            layout = c[0].selectbox("Layout", graphics.LAYOUTS, key=f"{key}_layout",
                                    index=graphics.LAYOUTS.index(spec.get("layout", "question"))
                                    if spec.get("layout") in graphics.LAYOUTS else 0)
            headline = c[1].text_input("Headline", spec.get("headline", ""), key=f"{key}_head")
            c = st.columns(3)
            highlight = c[0].text_input("Highlight words", spec.get("highlight", ""), key=f"{key}_hl")
            label = c[1].text_input("Label / big number", spec.get("label", ""), key=f"{key}_label")
            subtext = c[2].text_input("Subtext", spec.get("subtext", ""), key=f"{key}_sub")
            items = st.text_area("List rows (one per line)", "\n".join(spec.get("items") or []), height=100,
                                 key=f"{key}_items") if layout == "list" else ""
            new = {"layout": layout, "headline": headline, "highlight": highlight, "label": label, "subtext": subtext,
                   "items": [i for i in items.split("\n") if i.strip()]}
            new = {k: v for k, v in new.items() if v}
        b = st.columns(3)
        if b[0].button("Create graphic" if not d["image_path"] else "Re-create graphic", key=f"{key}_make",
                       type="primary", disabled=new is None, width="stretch"):
            review_queue.edit(uid(), d["id"], graphic_spec=new)
            try:
                review_queue.make_graphic(uid(), d["id"])
            except (ValueError, review_queue.QueueError) as e:
                st.error(str(e))
            else:
                st.rerun()
        if b[1].button("Text only", key=f"{key}_rm", width="stretch"):
            review_queue.remove_graphic(uid(), d["id"])
            st.rerun()
    show_images(d)
    if d["image_path"] and not d["slide_paths"]:
        canva_tools(d)


def canva_tools(d):
    key = f"c{d['id']}"
    if not has_canva:
        st.caption("Connect Canva on the Connections page to polish graphics there.")
        return
    c = st.columns(2)
    if not d["canva_design_id"]:
        if c[0].button("Edit in Canva", key=f"{key}_send", icon=":material/palette:", width="stretch"):
            with st.spinner("Sending to Canva…"):
                try:
                    res = canva.send_image(uid(), Path(d["image_path"]), f"LinkedIn draft {d['id']}")
                    review_queue.set_canva(uid(), d["id"], res["id"], res["edit_url"])
                    st.rerun()
                except (canva.CanvaError, Exception) as e:  # noqa: BLE001
                    st.error(str(e))
    else:
        if d["canva_edit_url"]:
            c[0].link_button("Open in Canva", d["canva_edit_url"], icon=":material/open_in_new:",
                             width="stretch")
        if c[1].button("Bring back from Canva", key=f"{key}_back", icon=":material/download:",
                       width="stretch"):
            with st.spinner("Exporting from Canva…"):
                try:
                    dest = review_queue.exports_dir(uid()) / f"canva-{d['id']}-{datetime.now():%H%M%S}.png"
                    canva.bring_back(uid(), d["canva_design_id"], dest)
                    review_queue.set_image(uid(), d["id"], dest, d["canva_design_id"], d["canva_edit_url"])
                    flash("Updated the graphic from Canva.")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(str(e))


def meta_line(d):
    bits = [f"#{d['id']}"]
    if d["predicted_engagement"]:
        bits.append(f"predicted engagement {pct(d['predicted_engagement'])}")
    if d["suggested_time"]:
        bits.append(f"suggested {str(d['suggested_time'])[:16].replace('T', ' ')}")
    bits.append(d["media_type"])
    st.caption(" · ".join(bits))
    if d["agent_notes"]:
        st.caption(f"AI note: {d['agent_notes']}")


# ---------- To review ----------
with tabs[0]:
    new_draft_form()
    drafts = review_queue.list_(uid(), "pending")
    if not drafts:
        st.info("Nothing to review. Ask the AI in **AI Marketing** to write a post, or write one above.")
    for d in drafts:
        with st.container(border=True):
            meta_line(d)
            left, right = st.columns([3, 2])
            with left:
                text = st.text_area("Post", d["text"], height=260, key=f"t{d['id']}", label_visibility="collapsed")
                st.caption(f"{len(text)} characters · first line shows before “see more”")
                b = st.columns(3)
                if b[0].button("Approve", key=f"ap{d['id']}", type="primary", icon=":material/check:",
                               width="stretch"):
                    review_queue.edit(uid(), d["id"], text=text)
                    review_queue.approve(uid(), d["id"])
                    flash(f"Draft #{d['id']} approved. Schedule it in the Approved tab.")
                    st.rerun()
                if b[1].button("Save edits", key=f"sv{d['id']}", width="stretch"):
                    review_queue.edit(uid(), d["id"], text=text)
                    flash("Saved.")
                    st.rerun()
                with b[2].popover("Reject", icon=":material/close:", width="stretch"):
                    note = st.text_area("What should change? (the AI reads this)", key=f"rn{d['id']}")
                    if st.button("Reject draft", key=f"rj{d['id']}"):
                        review_queue.reject(uid(), d["id"], note)
                        st.rerun()
            with right:
                graphic_editor(d)

# ---------- Approved: schedule ----------
with tabs[1]:
    drafts = review_queue.list_(uid(), ["approved", "failed"])
    if not has_buffer:
        st.warning("Connect Buffer on the Connections page to schedule posts to LinkedIn.")
    if drafts and not image_host.configured():
        st.caption("Images need Cloudinary hosting (set up by your admin) before Buffer can attach them. "
                   "Text-only posts work without it.")
    if not drafts:
        st.info("No approved drafts.")
    for d in drafts:
        with st.container(border=True):
            meta_line(d)
            if d["status"] == "failed":
                st.error(f"Last try failed: {d['reviewer_note']}")
            left, right = st.columns([3, 2])
            left.markdown(d["text"])
            with right:
                show_images(d)
                if d["graphic_spec"] and not d["image_path"]:
                    st.warning("Graphic not created yet.")
                when_mode = st.radio("When", ["Suggested / pick a time", "Next Buffer queue slot"],
                                     key=f"wm{d['id']}", horizontal=True)
                when = None
                if when_mode.startswith("Suggested"):
                    try:
                        default = datetime.fromisoformat(str(d["suggested_time"])[:16])
                    except (TypeError, ValueError):
                        default = now_local().replace(tzinfo=None, minute=0, second=0) + timedelta(days=1)
                    c = st.columns(2)
                    day = c[0].date_input("Date", default.date(), key=f"dd{d['id']}")
                    tm = c[1].time_input("Time", default.time(), key=f"dt{d['id']}")
                    when = datetime.combine(day, tm).isoformat(timespec="minutes")
                b = st.columns(2)
                if b[0].button("Schedule", key=f"sc{d['id']}", type="primary", icon=":material/schedule_send:",
                               disabled=not has_buffer, width="stretch"):
                    with st.spinner("Sending to Buffer…"):
                        try:
                            post = review_queue.schedule(uid(), d["id"], when)
                            flash(f"Draft #{d['id']} scheduled in Buffer ({post.get('dueAt') or 'next queue slot'}).")
                        except (review_queue.QueueError, buffer_api.BufferError) as e:
                            flash(f"Couldn't schedule: {e}", "error")
                    st.rerun()
                if b[1].button("Back to review", key=f"bk{d['id']}", width="stretch"):
                    review_queue.reopen(uid(), d["id"])
                    st.rerun()

# ---------- Scheduled ----------
with tabs[2]:
    drafts = review_queue.list_(uid(), "scheduled")
    if not drafts:
        st.info("Nothing scheduled yet.")
    for d in drafts:
        with st.container(border=True):
            st.caption(f"#{d['id']} · scheduled for {str(d['suggested_time'] or 'next Buffer slot')[:16]} · "
                       f"Buffer post {d['buffer_post_id']}")
            left, right = st.columns([3, 2])
            left.markdown(d["text"])
            with right:
                show_images(d)

# ---------- Rejected ----------
with tabs[3]:
    drafts = review_queue.list_(uid(), "rejected")
    if not drafts:
        st.info("No rejected drafts.")
    for d in drafts:
        with st.container(border=True):
            st.caption(f"#{d['id']} · your note: {d['reviewer_note'] or '(none)'}")
            st.markdown(d["text"])
            b = st.columns([1, 1, 3])
            if b[0].button("Back to review", key=f"ro{d['id']}"):
                review_queue.reopen(uid(), d["id"])
                st.rerun()
            if b[1].button("Delete", key=f"del{d['id']}"):
                review_queue.delete(uid(), d["id"])
                st.rerun()
            st.caption(f"Tip: ask the AI “Revise draft #{d['id']} using my note”.")
