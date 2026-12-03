"""Brand Kit: each person's logo, colors, fonts, background template, sample designs and brand guidelines.
Every graphic and every post the AI writes follows it."""
import streamlit as st
import ui
from ui import flash, show_flash, uid, user

from linkedin_agent import agent, brand, graphics

ui.header("Brand Kit", "Your logo, colors, fonts and style. Every graphic is made with it, and the AI writes in "
          "your voice and follows your brand guidelines.", eyebrow="Settings")
show_flash()

raw = brand.raw(uid())
kit = brand.kit(uid())
st.session_state.setdefault("up_n", 0)


def uploader(slot: str, label: str, types: list[str], help: str = ""):
    """Upload one file into a brand slot, show what's there, and allow removing it."""
    current = brand.file_path(uid(), slot)
    f = st.file_uploader(label, type=types, help=help or None, key=f"{slot}_{st.session_state.up_n}")
    if f is not None:
        try:
            brand.save_file(uid(), slot, f.name, f.getvalue())
            st.session_state.up_n += 1
            flash(f"{label} saved.")
            st.rerun()
        except brand.BrandError as e:
            st.error(str(e))
    if current:
        name = (raw.get("guidelines_name") if slot == "guidelines" else raw.get(f"{slot}_name")) or current.name
        st.caption(f":material/check_circle: Using **{name}**")
        if st.button("Remove", key=f"rm_{slot}", type="tertiary", icon=":material/delete:"):
            brand.remove_file(uid(), slot)
            st.rerun()
    return current


left, right = st.columns([1.35, 1], gap="large")

# ---------- live preview ----------
with right:
    with ui.card("preview"):
        ui.card_title("Live preview", "How your graphics look with this kit")
        out = brand._dir(uid()) / "preview"
        samples = [("list", {"headline": "3 ways to grow on LinkedIn", "label": "TIPS",
                             "items": ["Post at your best time", "Lead with a hook", "End with a question"],
                             "highlight": "grow"}),
                   ("question", {"headline": "Are you posting at the right time?", "highlight": "right time"}),
                   ("stat", {"headline": "This month we reached", "label": "5K", "subtext": "FOLLOWERS"}),
                   ("tip", {"headline": "Write the first line like a headline: it's all people see before "
                                        "'see more'.", "label": "Step 1"})]
        cols = st.columns(2)
        for i, (layout, kw) in enumerate(samples):
            try:
                p = graphics.make_post_graphic(layout=layout, out_dir=out, filename=f"preview-{layout}.png",
                                               brand=kit, **kw)
                cols[i % 2].image(str(p), width="stretch")
            except Exception as e:  # noqa: BLE001 - a bad font or image shouldn't break the page
                cols[i % 2].error(f"{layout}: {e}")
        c = kit["colors"]
        warn = []
        if brand.contrast(c["primary"], c["text_on_primary"]) < 3:
            warn.append("text on the background is hard to read")
        if brand.contrast(c["primary"], c["accent"]) < 1.8:
            warn.append("the accent blends into the background")
        if brand.contrast(c["accent"], c["primary"]) < 2.5:
            warn.append("tip slides (background-colored text on the accent) may be hard to read")
        if warn:
            st.warning("Check your colors: " + "; ".join(warn) + ".", icon=":material/contrast:")
    if not brand.is_set_up(uid()):
        st.info("You're seeing the starter kit. Add your name, logo and colors to make it yours.",
                icon=":material/palette:")

# ---------- editing ----------
with left:
    # A remembered section picker (tabs would jump back to the first one after every save).
    SECTIONS = {"Basics": ":material/badge:", "Logo & colors": ":material/palette:",
                "Fonts": ":material/font_download:", "Designs": ":material/collections:"}
    section = st.segmented_control("Section", list(SECTIONS), default="Basics", key="bk_section",
                                   format_func=lambda s: f"{SECTIONS[s]} {s}", label_visibility="collapsed") or "Basics"
    if section == "Basics":
        with ui.card("basics"):
            with st.form("basics", border=False):
                c = st.columns(2)
                name = c[0].text_input("Brand or business name", raw.get("name") or user()["name"])
                tagline = c[1].text_input("Tagline", raw.get("tagline", ""), placeholder="e.g. Shaping digital presence")
                c = st.columns(2)
                handle = c[0].text_input("LinkedIn handle", raw.get("handle", ""), placeholder="e.g. yourname")
                website = c[1].text_input("Website", raw.get("website", ""), placeholder="www.yourbrand.com")
                audience = st.text_input("Who you talk to", raw.get("audience", ""),
                                         placeholder="e.g. small business owners in the Philippines")
                voice = st.text_area("Brand voice", raw.get("voice", ""), height=90,
                                     placeholder="e.g. Friendly and practical. Short sentences. No jargon. Light emojis.")
                notes = st.text_area("Visual style notes", raw.get("design_notes", ""), height=90,
                                     placeholder="e.g. Bold condensed headlines, lots of white space, one accent color")
                pref = st.multiselect("Favorite graphic layouts", brand.graphic_layouts(),
                                      default=[x for x in raw.get("preferred_layouts") or [] if x in brand.graphic_layouts()],
                                      help="The AI prefers these when it plans graphics.")
                if st.form_submit_button("Save", type="primary", icon=":material/save:"):
                    brand.save(uid(), name=name.strip(), tagline=tagline.strip(), handle=handle.strip(),
                               website=website.strip(), audience=audience.strip(), voice=voice.strip(),
                               design_notes=notes.strip(), preferred_layouts=pref)
                    flash("Brand details saved.")
                    st.rerun()

    if section == "Logo & colors":
        with ui.card("logos"):
            ui.card_title("Logo", "Transparent PNG works best. Graphics pick the version that reads on your background.")
            c = st.columns(2)
            with c[0]:
                p = uploader("logo_dark_bg", "Logo for dark backgrounds", brand.IMAGE_TYPES,
                             "Usually a white or light version")
                if p:
                    st.html(f'<div style="background:#0B1F3A;padding:12px;border-radius:10px;text-align:center">'
                            f'<img src="{ui.thumb_src(str(p))}" style="max-height:60px;max-width:100%"></div>')
            with c[1]:
                p = uploader("logo_light_bg", "Logo for light backgrounds", brand.IMAGE_TYPES,
                             "Usually the full-color or dark version")
                if p:
                    st.html(f'<div style="background:#F4F5F7;padding:12px;border-radius:10px;text-align:center">'
                            f'<img src="{ui.thumb_src(str(p))}" style="max-height:60px;max-width:100%"></div>')
            if not (raw.get("logo_dark_bg") or raw.get("logo_light_bg")):
                st.caption("No logo yet: graphics show your brand name instead.")

        with ui.card("colors"):
            ui.card_title("Colors")
            sources = [p for p in (brand.file_path(uid(), "logo_light_bg"), brand.file_path(uid(), "logo_dark_bg"))
                       if p] + brand.references(uid())
            if st.button("Pick colors from my logo and designs", icon=":material/colorize:",
                         disabled=not sources, help=None if sources else "Upload a logo or sample designs first"):
                pal = brand.palette_from_images(sources)
                sug = brand.suggest_colors(pal)
                if sug:
                    brand.save(uid(), colors={**kit["colors"], **sug})
                    st.session_state.palette = pal
                    flash("Colors picked from your files. Adjust them below if needed.")
                    st.rerun()
            if st.session_state.get("palette"):
                st.html("<div class='muted'>Found in your files:</div><div style='display:flex;gap:6px;margin:4px 0 10px'>"
                        + "".join(f"<div title='{c}' style='width:34px;height:34px;border-radius:8px;background:{c};"
                                  "border:1px solid #ddd'></div>" for c in st.session_state.palette) + "</div>")
            with st.form("colors", border=False):
                cols = st.columns(3)
                picked = {}
                for i, (key, label) in enumerate(brand.COLOR_LABELS.items()):
                    picked[key] = cols[i % 3].color_picker(label, kit["colors"][key], key=f"col_{key}_{kit['colors'][key]}")
                b = st.columns([1.4, 1, 1.6])
                if b[0].form_submit_button("Save colors", type="primary"):
                    brand.save(uid(), colors={**kit["colors"], **{k: v.upper() for k, v in picked.items()}})
                    flash("Colors saved.")
                    st.rerun()
                if b[1].form_submit_button("Reset", type="tertiary"):
                    brand.save(uid(), colors=None)
                    st.session_state.pop("palette", None)
                    st.rerun()

    if section == "Fonts":
        with ui.card("fonts"):
            ui.card_title("Fonts", "Upload your brand fonts (.ttf or .otf). Until then, Poppins and Bebas Neue are used.")
            c = st.columns(2)
            with c[0]:
                uploader("font_heading", "Headline font", brand.FONT_TYPES, "Used for headlines, numbers and labels")
            with c[1]:
                uploader("font_body", "Body font", brand.FONT_TYPES, "Used for list rows and longer text")
            st.caption("Only upload fonts you're licensed to use. Free fonts: fonts.google.com → Download family.")
        with ui.card("background"):
            ui.card_title("Background template (optional)",
                          "Your own branded backdrop (texture, frame, pattern). Text and shapes are placed on top. "
                          "Square 1080×1080 works best; keep the middle fairly plain so text stays readable.")
            p = uploader("background", "Background image", brand.IMAGE_TYPES)
            if p:
                st.image(str(p), width=220)

    if section == "Designs":
        with ui.card("refs"):
            ui.card_title("Sample designs", f"Upload up to {brand.MAX_REFERENCES} of your existing posts or brand "
                                            "designs (PNG/JPG). Used to pick colors and to describe your style.")
            files = st.file_uploader("Sample designs", type=brand.IMAGE_TYPES, accept_multiple_files=True,
                                     key=f"refs_{st.session_state.up_n}", label_visibility="collapsed")
            if files:
                errs = []
                for f in files:
                    try:
                        brand.add_reference(uid(), f.name, f.getvalue())
                    except brand.BrandError as e:
                        errs.append(str(e))
                st.session_state.up_n += 1
                flash(" ".join(errs) if errs else f"Added {len(files)} sample design(s).", "warning" if errs else "success")
                st.rerun()
            refs = brand.references(uid())
            if refs:
                cols = st.columns(4)
                for i, p in enumerate(refs):
                    with cols[i % 4]:
                        st.image(str(p), width="stretch")
                        if st.button("Remove", key=f"rmref_{p.name}", type="tertiary"):
                            brand.remove_reference(uid(), p.name)
                            st.rerun()
        with ui.card("guide"):
            ui.card_title("Brand guidelines", "Your brand book or style guide (PDF, Word or text). The AI follows it "
                                              "when writing and planning graphics.")
            uploader("guidelines", "Guidelines file", brand.GUIDE_TYPES)
        with ui.card("analyze"):
            ui.card_title("Let the AI study your brand",
                          "Reads your sample designs and guidelines, then suggests colors, voice, audience and style "
                          "notes for you to review.")
            ready = agent.configured()
            has_input = bool(brand.references(uid()) or brand.file_path(uid(), "guidelines"))
            if st.button("Analyse my brand", type="primary", icon=":material/auto_awesome:",
                         disabled=not (ready and has_input),
                         help=None if ready and has_input else (
                             "Needs a Claude API key (ask your admin)" if not ready else
                             "Upload sample designs or guidelines first")):
                with st.spinner("Studying your designs…"):
                    try:
                        st.session_state.brand_suggestion = brand.analyze(uid(), user()["name"])
                    except brand.BrandError as e:
                        st.error(str(e))
                    except Exception as e:  # noqa: BLE001 - API errors shown to the user
                        st.error(f"Couldn't analyse right now: {e}")
            sug = st.session_state.get("brand_suggestion")
            if sug:
                if sug["colors"]:
                    st.html("<div style='display:flex;gap:8px;flex-wrap:wrap;margin:6px 0'>" + "".join(
                        f"<div style='text-align:center;font-size:.72rem'><div style='width:44px;height:44px;"
                        f"border-radius:10px;background:{v};border:1px solid #ddd'></div>"
                        f"{brand.COLOR_LABELS[k].split(' (')[0]}</div>" for k, v in sug["colors"].items()) + "</div>")
                for label, key in [("Voice", "voice"), ("Audience", "audience"), ("Style", "design_notes"),
                                   ("Headline font style", "heading_font_style")]:
                    if sug.get(key):
                        st.markdown(f"**{label}:** {sug[key]}")
                if sug["preferred_layouts"]:
                    st.markdown("**Layouts that fit:** " + ", ".join(sug["preferred_layouts"]))
                b = st.columns([1.2, 1, 2])
                if b[0].button("Apply to my kit", type="primary", icon=":material/check:"):
                    upd = {k: sug[k] for k in ("voice", "audience", "design_notes", "preferred_layouts") if sug.get(k)}
                    if sug["colors"]:
                        upd["colors"] = {**kit["colors"], **sug["colors"]}
                    brand.save(uid(), **upd)
                    st.session_state.pop("brand_suggestion")
                    flash("Applied. Check the preview and adjust anything you like.")
                    st.rerun()
                if b[1].button("Dismiss", type="tertiary"):
                    st.session_state.pop("brand_suggestion")
                    st.rerun()
