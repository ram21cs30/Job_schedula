"""Parts used on more than one page."""

from pathlib import Path

import streamlit as st

from app.dashboard import common as c
from app.database.models import GeneratedPost, Job
from app.services.ai_content import posts
from app.services.ai_content.formatters import to_whatsapp
from app.services.ai_content.settings import provider_from_settings
from app.services.ai_content.styles import PER_JOB_STYLES, STYLES
from app.services.ai_content.validator import has_errors
from app.services.media import cards, service as media_service

EDIT_LOCKED = ("scheduled", "publishing", "published", "failed")


def job_label(job: Job) -> str:
    return f"#{job.id}  {job.title}  ·  {job.company}"


def warnings_block(warnings: list[dict], missing: list[str]) -> None:
    if missing:
        st.info("Missing in the job data (left out of the post): " + ", ".join(missing), icon=":material/info:")
    for item in warnings:
        if item["level"] == "error":
            st.error(item["message"], icon=":material/error:")
        else:
            st.warning(item["message"], icon=":material/warning:")
    if not warnings:
        st.success("Fact check found nothing wrong.", icon=":material/verified:")


def post_editor(post_id: int, *, key: str) -> None:
    """Review one post: edit, approve, reject, regenerate, image, copy."""
    with c.db() as s:
        post = s.get(GeneratedPost, post_id)
        if post is None:
            st.error("This post no longer exists.")
            return
        jobs = [s.get(Job, i) for i in post.job_ids]
        snapshot = dict(
            status=post.status, approval=post.approval_status, style=post.style, platform=post.platform,
            content=post.content, ai_content=post.ai_content, warnings=list(post.warnings),
            missing=list(post.missing_info), image=post.image_path, alt=post.image_alt,
            edited=post.edited, model=post.model_name, cta=post.cta_type,
        )  # fmt: skip
        job_lines = [(j.title, j.company, j.application_link, j.source.name) for j in jobs if j]

    locked = snapshot["status"] in EDIT_LOCKED
    st.markdown(
        f"{c.badge(snapshot['status'])} {c.badge(snapshot['approval'])} "
        f"{c.badge(snapshot['platform'], 'info')} {c.badge(STYLES[snapshot['style']].label, 'mute')}"
        + (" " + c.badge("edited by you", "mute") if snapshot["edited"] else ""),
        unsafe_allow_html=True,
    )
    if job_lines:
        with st.expander("Source job information"):
            for title, company, link, source in job_lines:
                st.markdown(f"**{title}** at {company}  \nSource: {source}")
                if link:
                    st.link_button("Open the original listing", link, icon=":material/open_in_new:")

    left, right = st.columns([3, 2])
    with left:
        text = st.text_area(
            "Post text", value=snapshot["content"], height=320, key=f"{key}_text", disabled=locked,
            help="You can change anything. The fact check runs again when you save.",
        )
        st.caption(f"{len(text)} characters (LinkedIn allows 3000).")
    with right:
        st.markdown("**Fact check**")
        warnings_block(snapshot["warnings"], snapshot["missing"])

    if snapshot["image"] and Path(snapshot["image"]).is_file():
        st.image(snapshot["image"], caption=snapshot["alt"], width=320)

    if locked:
        st.info(f"This post is '{snapshot['status']}', so it cannot be changed here. Use the Queue page.", icon=":material/lock:")
        return

    override = False
    if has_errors(snapshot["warnings"]):
        override = st.checkbox(
            "I read the red messages and still want to approve this post", key=f"{key}_override"
        )

    if snapshot["style"] != "roundup":
        st.selectbox("Style for regenerate", ["(automatic)", *PER_JOB_STYLES], key=f"{key}_style",
                     format_func=lambda k: k if k == "(automatic)" else STYLES[k].label)

    b1, b2, b3, b4 = st.columns(4)
    if b1.button("Save edits", key=f"{key}_save", icon=":material/save:", disabled=text == snapshot["content"]):
        c.act(lambda: _edit(post_id, text), "Saved. The post needs approval again.")
        st.rerun()
    if b2.button("Approve", key=f"{key}_approve", type="primary", icon=":material/check:",
                 disabled=text != snapshot["content"] or snapshot["status"] == "approved"):
        if c.act(lambda: _approve(post_id, override), "Approved."):
            st.rerun()
    if b3.button("Reject", key=f"{key}_reject", icon=":material/close:"):
        c.act(lambda: _reject(post_id), "Rejected.")
        st.rerun()
    if b4.button("Regenerate", key=f"{key}_regen", icon=":material/refresh:"):
        style_choice = st.session_state.get(f"{key}_style", "(automatic)")
        with st.spinner("Writing again with the local model. This can take up to a minute."):
            c.act(lambda: _regenerate(post_id, None if style_choice == "(automatic)" else style_choice), "Rewritten. Review it again.")
        st.rerun()

    with st.expander("Copy, image and other platforms"):
        st.markdown("**Copy this text** (use the copy icon at the top right of the box)")
        st.code(text, language=None, wrap_lines=True)
        if snapshot["platform"] != "whatsapp":
            st.markdown("**WhatsApp version** (WhatsApp has no posting API, so paste it yourself)")
            st.code(to_whatsapp(text), language=None, wrap_lines=True)
        i1, i2 = st.columns(2)
        if i1.button("Create image card", key=f"{key}_img", icon=":material/image:", disabled=not cards.chromium_available()):
            with st.spinner("Drawing the image..."):
                c.act(lambda: _image(post_id), "Image created.")
            st.rerun()
        if snapshot["image"] and i2.button("Remove image", key=f"{key}_rmimg", icon=":material/hide_image:"):
            c.act(lambda: _remove_image(post_id))
            st.rerun()
        if not cards.chromium_available():
            st.caption("Image cards need Chromium: run `python -m playwright install chromium`.")
        target = st.selectbox("Copy this post to another platform", ["telegram"], key=f"{key}_clone")
        if st.button("Create copy", key=f"{key}_clonebtn", icon=":material/content_copy:"):
            c.act(lambda: _clone(post_id, target), f"Copy for {target} created. It needs its own approval.")
            st.rerun()


# --- actions (each opens its own database session, so the change is saved before the page redraws) ---


def _edit(post_id: int, text: str) -> None:
    with c.db() as s:
        posts.edit_post(s, post_id, text)


def _approve(post_id: int, override: bool) -> bool:
    with c.db() as s:
        posts.approve_post(s, post_id, override=override)
    return True


def _reject(post_id: int) -> None:
    with c.db() as s:
        posts.reject_post(s, post_id)


def _regenerate(post_id: int, style: str | None) -> None:
    provider = provider_from_settings(c.engine())
    with c.db() as s:
        posts.regenerate_post(s, post_id, provider, style=style)


def _image(post_id: int) -> None:
    with c.db() as s:
        media_service.attach_image(s, post_id)


def _remove_image(post_id: int) -> None:
    with c.db() as s:
        media_service.remove_image(s, post_id)


def _clone(post_id: int, platform: str) -> None:
    with c.db() as s:
        posts.clone_to_platform(s, post_id, platform)
