"""Review Queue: edit, approve, design and schedule drafts. Nothing reaches LinkedIn without a click here."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st
import ui
from ui import flash, pct, show_flash, uid, user

from linkedin_agent import brand, buffer_api, canva, graphics, image_host, review_queue, templates, vault
from linkedin_agent.timeutil import now_local

ui.header("Review Queue", "Every post waits here for you. Edit it, check how it looks in the feed, approve it, "
          "then schedule it to LinkedIn.", eyebrow="Workspace")
show_flash()

counts = review_queue.counts(uid())
has_buffer = buffer_api.configured(uid())
has_canva = vault.connected(uid(), "canva")
BRAND = brand.kit(uid())  # this person's brand kit
SUBTITLE = BRAND.get("name", "")
LIMIT = 3000


def preview(d, text=None):
    imgs = d["slide_paths"] or ([d["image_path"]] if d["image_path"] else [])
    when = ui.fmt_time(d["suggested_time"]) if d["suggested_time"] else "Now"
    ui.linkedin_preview(text if text is not None else d["text"], user()["name"], SUBTITLE, imgs, when)


def meta(d):
    bits = [ui.status_chip(d["status"]), ui.chip(f"#{d['id']}")]
    if d["predicted_engagement"]:
        bits.append(ui.chip(f"Predicted engagement {pct(d['predicted_engagement'])}", "gold"))
    if d["suggested_time"]:
        bits.append(ui.chip(f"◷ {ui.fmt_time(d['suggested_time'])}"))
    bits.append(ui.chip({"none": "Text only", "image": "Image", "carousel": "Carousel"}.get(d["media_type"],
                                                                                          d["media_type"])))
    st.html(" ".join(bits))
    if d["agent_notes"]:
        st.caption(f":material/auto_awesome: **Why the AI picked this:** {d['agent_notes']}")


def writing_tips(text: str):
    """Quick checks on the caption, the way a LinkedIn editor would look at it."""
    first = text.strip().split("\n")[0] if text.strip() else ""
    tags = len(re.findall(r"#\w+", text))
    hints = [f"{len(text):,} / {LIMIT:,} characters"]
    hints.append(f"hook: {len(first)} chars" + (" ✓" if 0 < len(first) <= 120 else " · keep the first line under ~120"))
    hints.append(f"{tags} hashtag{'s' if tags != 1 else ''}" + (" · 3–5 is plenty" if tags > 5 else ""))
    if "?" not in text:
        hints.append("no question for comments")
    st.caption(" · ".join(hints))
    if len(text) > LIMIT:
        st.error(f"LinkedIn posts can be at most {LIMIT:,} characters.", icon=":material/error:")


def photo_picker(current: str, key: str) -> str:
    """Choose a photo from the Brand Kit photo library, or upload a new one into it."""
    pics = [p.name for p in brand.photos(uid())]
    c = st.columns([1.4, 1], vertical_alignment="bottom")
    choice = c[0].selectbox("Photo", ["(no photo yet)"] + pics, key=f"{key}_photo",
                            index=pics.index(current) + 1 if current in pics else 0)
    up = c[1].file_uploader("Add a photo", type=brand.IMAGE_TYPES, key=f"{key}_photo_up_{st.session_state.get('up_n', 0)}",
                            label_visibility="collapsed")
    if up is not None:
        try:
            name = brand.add_photo(uid(), up.name, up.getvalue())
            st.session_state[f"{key}_photo"] = name
            st.session_state["up_n"] = st.session_state.get("up_n", 0) + 1
            st.rerun()
        except brand.BrandError as e:
            st.error(str(e))
    if choice != "(no photo yet)":
        st.image(str(brand.photos_dir(uid()) / choice), width=160)
    return "" if choice == "(no photo yet)" else choice


def spec_fields(spec: dict, labels: dict, key: str) -> dict:
    """The inputs a layout needs, in its order; returns the filled-in fields."""
    out = {}
    for f, label in labels.items():
        if f == "photo":
            out[f] = photo_picker(spec.get("photo", ""), key)
        elif f == "items":
            raw = st.text_area(label + " (one per line)", "\n".join(spec.get("items") or []), height=110,
                               key=f"{key}_items")
            out[f] = [i for i in raw.split("\n") if i.strip()]
        elif f == "subtext":
            out[f] = st.text_area(label, spec.get("subtext", ""), height=80, key=f"{key}_sub")
        elif f == "icon":
            icons = ["(automatic)"] + graphics.ICONS
            cur = spec.get("icon", "")
            pick = st.selectbox(label, icons, index=icons.index(cur) if cur in icons else 0, key=f"{key}_icon")
            out[f] = "" if pick == "(automatic)" else pick
        else:
            out[f] = st.text_input(label, spec.get(f, ""), key=f"{key}_{f}")
    return out


def graphic_editor(d):
    spec = d["graphic_spec"]
    key = f"g{d['id']}"
    if not spec:
        if st.button("Add a graphic", key=f"{key}_add", icon=":material/add_photo_alternate:", width="stretch"):
            review_queue.edit(uid(), d["id"], graphic_spec={"layout": "question",
                                                             "headline": d["text"].split("\n")[0][:60]})
            st.rerun()
        return
    if not d["image_path"]:
        st.warning("The graphic hasn't been created yet.", icon=":material/image:")
    with st.expander("Edit graphic", icon=":material/palette:", expanded=not d["image_path"]):
        new = None
        if graphics.is_carousel(spec):
            raw = st.text_area("Slides (JSON)", json.dumps(spec.get("slides", []), indent=2), height=220,
                               key=f"{key}_slides")
            try:
                new = {**spec, "slides": graphics.clean_slides(json.loads(raw), BRAND)}
            except (ValueError, json.JSONDecodeError) as e:
                st.error(str(e))
        else:
            options = graphics.all_layouts(BRAND)
            layout = st.selectbox("Layout", options, key=f"{key}_layout",
                                  index=options.index(spec["layout"]) if spec.get("layout") in options else 0,
                                  format_func=lambda x: graphics.layout_label(BRAND, x),
                                  help="★ = layouts learned from your own designs (Brand Kit → Designs).")
            mine = graphics.my_layouts(BRAND).get(layout)
            if mine:
                labels = {"headline": "Headline", "highlight": "Highlight words"}
                labels.update({f: templates.ROLE_HELP.get(f, f).capitalize() for f in templates.fields(mine)})
            else:
                labels = graphics.LAYOUT_FIELDS.get(graphics._ALIASES.get(layout, layout), {"headline": "Headline"})
            new = {"layout": layout, **spec_fields(spec, labels, key)}
            new = {k: v for k, v in new.items() if v}
        b = st.columns(2)
        if b[0].button("Create graphic" if not d["image_path"] else "Update graphic", key=f"{key}_make",
                       type="primary", disabled=new is None, width="stretch", icon=":material/brush:"):
            review_queue.edit(uid(), d["id"], graphic_spec=new)
            try:
                review_queue.make_graphic(uid(), d["id"])
                st.rerun()
            except (ValueError, review_queue.QueueError) as e:
                st.error(str(e))
        if b[1].button("Make text only", key=f"{key}_rm", width="stretch", icon=":material/hide_image:"):
            review_queue.remove_graphic(uid(), d["id"])
            st.rerun()
    if d["image_path"] and not d["slide_paths"]:
        canva_tools(d)
    if d["slide_paths"] and len(d["slide_paths"]) > 1:
        with st.expander(f"All {len(d['slide_paths'])} slides", icon=":material/view_carousel:"):
            cols = st.columns(4)
            for i, p in enumerate(d["slide_paths"]):
                if Path(p).exists():
                    cols[i % 4].image(p, caption=f"{i + 1}", width="stretch")


def canva_tools(d):
    key = f"c{d['id']}"
    if not has_canva:
        st.caption(":material/palette: Connect Canva (Connections) to polish graphics there.")
        return
    c = st.columns(2)
    if not d["canva_design_id"]:
        if c[0].button("Edit in Canva", key=f"{key}_send", icon=":material/open_in_new:", width="stretch"):
            with st.spinner("Sending to Canva…"):
                try:
                    res = canva.send_image(uid(), Path(d["image_path"]), f"LinkedIn draft {d['id']}")
                    review_queue.set_canva(uid(), d["id"], res["id"], res["edit_url"])
                    st.rerun()
                except Exception as e:  # noqa: BLE001 - Canva or network errors, shown to the user
                    st.error(str(e))
    else:
        if d["canva_edit_url"]:
            c[0].link_button("Open in Canva", d["canva_edit_url"], icon=":material/open_in_new:", width="stretch")
        if c[1].button("Bring back from Canva", key=f"{key}_back", icon=":material/download:", width="stretch"):
            with st.spinner("Exporting from Canva…"):
                try:
                    dest = review_queue.exports_dir(uid()) / f"canva-{d['id']}-{datetime.now():%H%M%S}.png"
                    canva.bring_back(uid(), d["canva_design_id"], dest)
                    review_queue.set_image(uid(), d["id"], dest, d["canva_design_id"], d["canva_edit_url"])
                    flash("Updated the graphic from Canva.")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(str(e))


def new_draft():
    with st.popover("Write a post", icon=":material/edit_square:", width="stretch"):
        with st.form("new_draft", clear_on_submit=True, border=False):
            text = st.text_area("Your LinkedIn post", height=200, placeholder="Start with a strong first line…")
            layout = st.selectbox("Graphic", ["Text only"] + graphics.all_layouts(BRAND),
                                  format_func=lambda x: x if x == "Text only" else graphics.layout_label(BRAND, x))
            headline = st.text_input("Graphic headline", placeholder="Uses your first line if empty")
            if st.form_submit_button("Add to queue", type="primary", width="stretch") and text.strip():
                spec = None
                if layout != "Text only":
                    spec = {"layout": layout, "headline": headline or text.split("\n")[0][:60]}
                    if "items" in graphics.LAYOUT_FIELDS.get(layout, {}):
                        spec["items"] = [ln.strip("-•1234567890. ").strip() for ln in text.split("\n")
                                         if ln.strip()][1:5] or ["Point one", "Point two", "Point three"]
                    if layout == "stat":
                        spec["label"] = "1"
                did = review_queue.add(uid(), text.strip(), spec)
                flash(f"Draft #{did} added. Create its graphic below.")
                st.rerun()


ui.kpis([{"label": "Needs review", "value": counts["pending"]},
         {"label": "Approved", "value": counts["approved"] + counts["failed"]},
         {"label": "Scheduled", "value": counts["scheduled"], "accent": True},
         {"label": "Rejected", "value": counts["rejected"]}])
bar = st.columns([3, 1.5, 1.2], vertical_alignment="center")
bar[1].page_link("views/ai_marketing.py", label="Ask the AI for a post", icon=":material/auto_awesome:")
with bar[2]:
    new_draft()

tabs = st.tabs([f"Needs review · {counts['pending']}", f"Approved · {counts['approved'] + counts['failed']}",
                f"Scheduled · {counts['scheduled']}", f"Rejected · {counts['rejected']}"])

# ---------- Needs review ----------
with tabs[0]:
    drafts = review_queue.list_(uid(), "pending")
    if not drafts:
        ui.empty("You're all caught up", "Ask the AI in AI Marketing to write a post, or write one yourself.")
    for d in drafts:
        with ui.card(f"pending_{d['id']}"):
            meta(d)
            left, right = st.columns([1.1, 1], gap="large")
            with left:
                text = st.text_area("Caption", d["text"], height=320, key=f"t{d['id']}")
                writing_tips(text)
                b = st.columns([1.3, 1, 1])
                if b[0].button("Approve", key=f"ap{d['id']}", type="primary", icon=":material/check:", width="stretch",
                               disabled=len(text) > LIMIT or bool(d["graphic_spec"] and not d["image_path"]),
                               help="Create the graphic first" if d["graphic_spec"] and not d["image_path"] else None):
                    review_queue.edit(uid(), d["id"], text=text)
                    review_queue.approve(uid(), d["id"])
                    flash(f"Draft #{d['id']} approved. Pick a time in the Approved tab.")
                    st.rerun()
                if b[1].button("Save", key=f"sv{d['id']}", icon=":material/save:", width="stretch",
                               disabled=text == d["text"]):
                    review_queue.edit(uid(), d["id"], text=text)
                    flash("Saved.")
                    st.rerun()
                with b[2].popover("Reject", icon=":material/close:", width="stretch"):
                    note = st.text_area("What should change?", key=f"rn{d['id']}",
                                        placeholder="e.g. Make it a personal story, less salesy",
                                        help="The AI reads this when you ask it to revise the draft.")
                    if st.button("Reject draft", key=f"rj{d['id']}", type="primary"):
                        review_queue.reject(uid(), d["id"], note)
                        st.rerun()
                graphic_editor(d)
            with right:
                st.caption(":material/visibility: **Feed preview** · the dashed line is where LinkedIn cuts to "
                           "“…see more”")
                preview(d, text)

# ---------- Approved: schedule ----------
with tabs[1]:
    drafts = review_queue.list_(uid(), ["approved", "failed"])
    if not has_buffer:
        st.warning("Connect Buffer to schedule posts to LinkedIn.", icon=":material/link_off:")
        st.page_link("views/connections.py", label="Go to Connections", icon=":material/hub:")
    if drafts and not image_host.configured() and any(d["image_path"] for d in drafts):
        st.info("Posts with images need image hosting (Cloudinary) set by your admin before Buffer can attach them. "
                "Text-only posts work now.", icon=":material/info:")
    if not drafts:
        ui.empty("No approved posts yet", "Approve a draft in Needs review and it shows up here to schedule.")
    for d in drafts:
        with ui.card(f"approved_{d['id']}"):
            meta(d)
            if d["status"] == "failed":
                st.error(f"Last try failed: {d['reviewer_note']}", icon=":material/error:")
            left, right = st.columns([1, 1.1], gap="large")
            with left:
                preview(d)
            with right:
                ui.card_title("When should it go out?")
                mode = st.segmented_control("When", ["Pick a time", "Next Buffer slot"], default="Pick a time",
                                            key=f"wm{d['id']}", label_visibility="collapsed")
                when = None
                if mode != "Next Buffer slot":
                    try:
                        default = datetime.fromisoformat(str(d["suggested_time"])[:16])
                    except (TypeError, ValueError):
                        default = now_local().replace(tzinfo=None, minute=0, second=0, microsecond=0) + timedelta(days=1)
                    if default < now_local().replace(tzinfo=None):
                        default = now_local().replace(tzinfo=None, minute=0, second=0, microsecond=0) + timedelta(hours=2)
                    c = st.columns(2)
                    day = c[0].date_input("Date", default.date(), key=f"dd{d['id']}")
                    tm = c[1].time_input("Time", default.time(), key=f"dt{d['id']}", step=900)
                    when = datetime.combine(day, tm).isoformat(timespec="minutes")
                    if d["suggested_time"]:
                        st.caption(":material/insights: Suggested from your data: "
                                   f"**{ui.fmt_time(d['suggested_time'])}**")
                else:
                    st.caption("Buffer adds it to your LinkedIn posting schedule.")
                if st.button("Schedule on LinkedIn", key=f"sc{d['id']}", type="primary",
                             icon=":material/schedule_send:", disabled=not has_buffer, width="stretch"):
                    with st.spinner("Sending to Buffer…"):
                        try:
                            post = review_queue.schedule(uid(), d["id"], when)
                            flash(f"Draft #{d['id']} scheduled for {ui.fmt_time(post.get('dueAt')) if post.get('dueAt') else 'the next Buffer slot'}.")
                        except (review_queue.QueueError, buffer_api.BufferError) as e:
                            flash(f"Couldn't schedule: {e}", "error")
                    st.rerun()
                if st.button("Back to review", key=f"bk{d['id']}", icon=":material/undo:", type="tertiary"):
                    review_queue.reopen(uid(), d["id"])
                    st.rerun()

# ---------- Scheduled ----------
with tabs[2]:
    drafts = review_queue.list_(uid(), "scheduled")
    if not drafts:
        ui.empty("Nothing scheduled yet", "Scheduled posts appear here with their go-live time.")
    cols = st.columns(2)
    for i, d in enumerate(drafts):
        with cols[i % 2], ui.card(f"sched_{d['id']}"):
            st.html(ui.chip(f"◷ {ui.fmt_time(d['suggested_time']) if d['suggested_time'] else 'Next Buffer slot'}",
                            "scheduled") + " " + ui.chip(f"#{d['id']}"))
            preview(d)

# ---------- Rejected ----------
with tabs[3]:
    drafts = review_queue.list_(uid(), "rejected")
    if not drafts:
        ui.empty("No rejected drafts")
    for d in drafts:
        with ui.card(f"rej_{d['id']}"):
            meta(d)
            st.markdown(f":material/sticky_note_2: **Your note:** {d['reviewer_note'] or '(none)'}")
            with st.expander("Show the post"):
                st.text(d["text"])
            b = st.columns([1.4, 1.4, 1, 3])
            b[0].page_link("views/ai_marketing.py", label="Ask AI to revise", icon=":material/auto_awesome:")
            if b[1].button("Back to review", key=f"ro{d['id']}", icon=":material/undo:"):
                review_queue.reopen(uid(), d["id"])
                st.rerun()
            if b[2].button("Delete", key=f"del{d['id']}", icon=":material/delete:", type="tertiary"):
                review_queue.delete(uid(), d["id"])
                st.rerun()
