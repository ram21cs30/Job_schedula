import time as clock
from urllib.parse import urlsplit
from zoneinfo import available_timezones

import pandas as pd
import streamlit as st
from pydantic import ValidationError
from sqlalchemy import select

from app.config import get_settings
from app.dashboard import common as c
from app.database.models import JobSource
from app.database.settings_store import load_settings, save_settings
from app.services import maintenance
from app.services.ai_content.settings import AI_KEY, AISettings, installed_ollama_models, provider_from_settings
from app.services.ai_content.styles import PER_JOB_STYLES, STYLES
from app.services.automation.settings import AUTOMATION_KEY, AutomationSettings
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig, RssFeedConfig
from app.services.canva import credentials as canva_credentials
from app.services.canva import oauth as canva_oauth
from app.services.linkedin import credentials, oauth
from app.services.linkedin.client import LinkedInAPIError, LinkedInClient
from app.services.publishers.telegram import TelegramPublisher
from app.services.scheduling.settings import DAY_NAMES, SCHEDULE_KEY, ScheduleSettings


def _save(key: str, model) -> bool:
    def run():
        with c.db() as s:
            save_settings(s, key, model)
        return True
    return bool(c.act(run, "Saved."))


def _discovery_tab() -> None:
    with c.db() as s:
        cfg = load_settings(s, DISCOVERY_KEY, DiscoveryConfig)
    st.write("Jobs are read only from public career-board APIs (Greenhouse, Lever) and RSS feeds you choose. LinkedIn, Naukri and Indeed are never scraped. For RSS feeds, check that the feed's terms allow this use.")
    with st.form("discovery"):
        a, b = st.columns(2)
        keywords = a.text_area("Job keywords", "\n".join(cfg.keywords), help="One per line. A job must contain all words of at least one line in its title or skills. Empty means every job.")
        locations = b.text_area("Locations", "\n".join(cfg.locations), help="A job passes if its location contains one of these. Empty means everywhere.")
        experience = a.text_input("Experience levels", ", ".join(cfg.experience_levels), placeholder="junior, senior, lead")
        greenhouse = b.text_area("Greenhouse boards", "\n".join(cfg.greenhouse_boards), help="The name in boards.greenhouse.io/<name>, one per line.")
        lever = a.text_area("Lever companies", "\n".join(cfg.lever_companies), help="The name in jobs.lever.co/<name>, one per line.")
        feeds = st.data_editor(
            pd.DataFrame([f.model_dump() for f in cfg.rss_feeds] or [{"name": "", "url": "", "company_in_title": False}]),
            num_rows="dynamic", use_container_width=True, key="rss_editor",
            column_config={"company_in_title": st.column_config.CheckboxColumn("Title is 'Company: Job'")},
        )
        n1, n2, n3, n4 = st.columns(4)
        interval = n1.number_input("Search every (hours)", 1, 168, cfg.interval_hours)
        max_jobs = n2.number_input("Max new jobs per run", 1, 500, cfg.max_jobs_per_run)
        max_age = n3.number_input("Close jobs older than (days)", 1, 365, cfg.max_age_days)
        repost = n4.number_input("Count as repost after (days)", 1, 365, cfg.repost_after_days)
        verify = st.checkbox("Check that job links still work", cfg.verify_links)
        if st.form_submit_button("Save", type="primary"):
            try:
                rss = [RssFeedConfig(**row) for row in feeds.to_dict("records") if str(row.get("url", "")).strip()]
                new = DiscoveryConfig(
                    keywords=keywords, locations=locations, experience_levels=experience, greenhouse_boards=greenhouse,
                    lever_companies=lever, rss_feeds=rss, interval_hours=interval, max_jobs_per_run=max_jobs,
                    max_age_days=max_age, repost_after_days=repost, verify_links=verify,
                )
            except (ValidationError, TypeError) as exc:
                st.error(c.explain(exc) if isinstance(exc, ValidationError) else str(exc), icon=":material/error:")
            else:
                _save(DISCOVERY_KEY, new)


def _schedule_tab() -> None:
    cfg = c.schedule_settings()
    zones = sorted(available_timezones())
    with st.form("schedule"):
        tz = st.selectbox("Timezone", zones, index=zones.index(cfg.timezone) if cfg.timezone in zones else 0)
        slots = st.text_input("Posting times", ", ".join(cfg.slots), help="24-hour clock in your timezone, for example 11:00, 16:00")
        days = st.multiselect("Days", range(7), default=cfg.days, format_func=lambda d: DAY_NAMES[d])
        a, b = st.columns(2)
        per_day = a.number_input("Maximum posts per day", 1, 20, cfg.max_posts_per_day)
        gap = b.number_input("Minimum minutes between posts", 0, 1440, cfg.min_interval_minutes)
        if st.form_submit_button("Save", type="primary"):
            try:
                new = ScheduleSettings(timezone=tz, slots=slots, days=days, max_posts_per_day=per_day, min_interval_minutes=gap)
            except ValidationError as exc:
                st.error(c.explain(exc), icon=":material/error:")
            else:
                if _save(SCHEDULE_KEY, new):
                    st.caption("The worker picks up a new timezone after it is restarted.")


def _automation_tab() -> None:
    with c.db() as s:
        cfg = load_settings(s, AUTOMATION_KEY, AutomationSettings)
        sources = [n for (n,) in s.execute(select(JobSource.name).order_by(JobSource.name))]
    with st.form("automation"):
        st.markdown("**Drafts**")
        auto_generate = st.toggle("Write drafts for new jobs automatically", cfg.auto_generate, help="Drafts always wait for your approval unless you turn on the publishing switches below.")
        a, b = st.columns(2)
        per_run = a.number_input("Drafts per run", 1, 20, cfg.drafts_per_run)
        platforms = b.multiselect("Platforms", ["linkedin", "telegram"], default=[p for p in cfg.platforms if p in ("linkedin", "telegram")] or ["linkedin"])
        styles = st.multiselect("Styles to rotate", PER_JOB_STYLES, default=cfg.enabled_styles, format_func=lambda k: STYLES[k].label)
        images = st.toggle("Create an image card with each draft", cfg.make_images)
        st.markdown("**Scheduling**")
        auto_schedule = st.toggle("After I approve a post, schedule it in the next free slot", cfg.auto_schedule_approved)
        st.markdown("**Publishing without me (off by default)**")
        require = st.toggle("Every post needs my approval", cfg.require_approval)
        auto_pub = st.toggle("Allow automatic publishing", cfg.auto_publish_enabled)
        trusted = st.multiselect("Trusted sources", sorted(set(sources) | set(cfg.trusted_sources)), default=cfg.trusted_sources)
        st.caption("A post is approved by itself only when ALL of these are true: automatic publishing is on, approval is switched off, the job comes from a trusted source, and the fact check found nothing at all.")
        if st.form_submit_button("Save", type="primary"):
            try:
                new = AutomationSettings(
                    auto_generate=auto_generate, drafts_per_run=per_run, platforms=platforms or ["linkedin"],
                    enabled_styles=styles, make_images=images, auto_schedule_approved=auto_schedule,
                    require_approval=require, auto_publish_enabled=auto_pub, trusted_sources=trusted,
                )
            except ValidationError as exc:
                st.error(c.explain(exc), icon=":material/error:")
            else:
                _save(AUTOMATION_KEY, new)
                if new.can_auto_publish:
                    st.warning("Automatic publishing is ON for trusted sources. Posts that pass the fact check will go out without you reading them.", icon=":material/warning:")


def _ai_tab() -> None:
    with c.db() as s:
        cfg = load_settings(s, AI_KEY, AISettings)
    installed = installed_ollama_models()
    if not installed:
        st.warning("Ollama is not answering. Start it, then refresh this page.", icon=":material/memory:")
    with st.form("ai"):
        options = sorted(set(installed) | {cfg.model})
        model = st.selectbox("Local model (Ollama)", options, index=options.index(cfg.model), help="Smaller models are faster on this computer. Download more with: ollama pull <name>")
        timeout = st.number_input("Give up after (seconds)", 10, 1800, int(cfg.timeout_seconds))
        if st.form_submit_button("Save", type="primary"):
            _save(AI_KEY, AISettings(model=model, timeout_seconds=timeout))
    if st.button("Test the model", icon=":material/bolt:"):
        def run():
            started = clock.time()
            text = provider_from_settings(c.engine()).generate("Write one short sentence announcing a Python developer opening.")
            return text, clock.time() - started
        with st.spinner("Asking the model..."):
            out = c.act(run)
        if out:
            st.success(f"Answered in {out[1]:.0f} seconds:")
            st.write(out[0])


def _login_url() -> str:
    parts = urlsplit(get_settings().linkedin_redirect_uri)
    return f"{parts.scheme}://{parts.netloc}/auth/linkedin/login"


def _linkedin_tab() -> None:
    settings = get_settings()
    with c.db() as s:
        status = credentials.connection_status(s)
    st.write("Publishing uses LinkedIn's official API only. It needs a LinkedIn developer app linked to your Company Page, and LinkedIn must approve the Community Management API (w_organization_social) for it. Approval is not guaranteed. Without it, everything else still works and you copy approved posts by hand.")

    rows = [
        ("App keys in .env", oauth.is_configured()),
        ("Token encryption key in .env", bool(settings.token_encryption_key)),
        ("Logged in to LinkedIn", status.connected),
        ("Page selected", bool(status.organization_id)),
    ]
    for label, ok in rows:
        st.markdown(f"{c.badge('ready' if ok else 'not set', 'ok' if ok else 'warn')} {label}", unsafe_allow_html=True)
    if status.connected and status.days_left is not None:
        st.caption(f"Login valid for about {status.days_left} more day(s). {'It can renew itself.' if status.has_refresh_token else 'LinkedIn then asks you to log in again.'}")
    if status.scope:
        st.caption(f"Granted permissions: {status.scope}")

    st.link_button("Log in to LinkedIn", _login_url(), icon=":material/login:", disabled=not (oauth.is_configured() and settings.token_encryption_key),
                   help="The API must be running: python run.py api")

    if status.connected:
        if st.button("Find the Pages I administer", icon=":material/search:"):
            def run():
                with c.db() as s:
                    token = credentials.get_access_token(s)
                try:
                    return LinkedInClient(token, settings.linkedin_api_version).list_admin_organizations()
                except LinkedInAPIError as exc:
                    raise ValueError(str(exc)) from exc
            found = c.act(run)
            if found is not None:
                st.session_state["found_pages"] = found
                if not found:
                    st.warning("LinkedIn returned no Pages. Type your Page id below.")
        with st.form("page"):
            known = st.session_state.get("found_pages", [])
            org = st.text_input("Page id (numbers from your Page admin URL)", status.organization_id or (known[0] if known else ""))
            name = st.text_input("Page name (optional)", status.organization_name or "")
            if st.form_submit_button("Use this Page"):
                def save():
                    with c.db() as s:
                        credentials.set_organization(s, org, name)
                c.act(save, "Page saved.")
                st.rerun()
        if known:
            st.caption("Pages you administer: " + ", ".join(known))
        sure = st.checkbox("Remove the saved LinkedIn login")
        if st.button("Disconnect", disabled=not sure, icon=":material/link_off:"):
            def remove():
                with c.db() as s:
                    return credentials.disconnect(s)
            c.act(remove, "Disconnected.")
            st.rerun()

    st.divider()
    st.markdown("**Telegram** (optional, free)")
    st.markdown(f"{c.badge('ready' if TelegramPublisher().is_configured() else 'not set', 'ok' if TelegramPublisher().is_configured() else 'warn')} TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env", unsafe_allow_html=True)
    st.caption("WhatsApp groups, Instagram, Facebook and Threads are not connected: WhatsApp has no posting API for groups, and the others need a Meta developer app. Use the copy boxes for WhatsApp.")


def _canva_login_url() -> str:
    parts = urlsplit(get_settings().canva_redirect_uri)
    return f"{parts.scheme}://{parts.netloc}/auth/canva/login"


def _canva_tab() -> None:
    settings = get_settings()
    with c.db() as s:
        status = canva_credentials.connection_status(s)
    st.write("Fills your own Canva Brand Template with each job's title, company and details, then exports it as the post image. If your template has a 'photo' image field, a brand-new AI image (Canva MCP) is generated and placed there first -- turn on 'Canva MCP' under Outside Canva > Configuration > Integration methods in the developer portal to enable this. AI video is not available yet (Canva has no video-generation API). If anything here is not set up or fails, posts fall back to the built-in local card.")

    rows = [
        ("App keys in .env", canva_oauth.is_configured()),
        ("Token encryption key in .env", bool(settings.token_encryption_key)),
        ("Logged in to Canva", status.connected),
        ("Brand Template id saved", bool(status.brand_templates)),
    ]
    for label, ok in rows:
        st.markdown(f"{c.badge('ready' if ok else 'not set', 'ok' if ok else 'warn')} {label}", unsafe_allow_html=True)
    if status.scope:
        st.caption(f"Granted permissions: {status.scope}")

    st.link_button(
        "Log in to Canva", _canva_login_url(), icon=":material/login:",
        disabled=not (canva_oauth.is_configured() and settings.token_encryption_key),
        help="The API must be running: python run.py api",
    )  # fmt: skip

    if status.connected:
        if status.brand_templates:
            st.caption("Saved Brand Templates (one is picked at random for each post):")
            for t in status.brand_templates:
                col1, col2 = st.columns([5, 1])
                col1.write(f"{t.name or t.template_id} ({t.template_id})" if t.name else t.template_id)
                if col2.button("Remove", key=f"canva_remove_{t.template_id}"):
                    def remove_template(tid=t.template_id):
                        with c.db() as s:
                            canva_credentials.remove_brand_template(s, tid)
                    if c.act(remove_template, "Removed."):
                        st.rerun()
        with st.form("canva_template", clear_on_submit=True):
            template_id = st.text_input(
                "Add a Brand Template id",
                help="From the template's Canva share link, the part after /design/ and before /view or /edit.",
            )
            template_name = st.text_input("Name (optional, just a label)")
            if st.form_submit_button("Add"):
                def save():
                    with c.db() as s:
                        canva_credentials.add_brand_template(s, template_id, template_name)
                if c.act(save, "Brand Template added."):
                    st.rerun()
        st.caption("Each template needs text placeholders named exactly: title, company, details, brand.")
        sure = st.checkbox("Remove the saved Canva login", key="canva_disconnect_sure")
        if st.button("Disconnect", disabled=not sure, icon=":material/link_off:", key="canva_disconnect"):
            def remove():
                with c.db() as s:
                    return canva_credentials.disconnect(s)
            c.act(remove, "Disconnected.")
            st.rerun()


def _maintenance_tab() -> None:
    with c.db() as s:
        info = maintenance.stats(c.engine(), s)
    size = f"{info['size_bytes'] / 1_000_000:.1f} MB" if info["size_bytes"] else "n/a"
    for column, (label, value) in zip(st.columns(6), [("Database size", size), ("Jobs", info["jobs"]), ("Posts", info["posts"]), ("Queue", info["queue"]), ("Published", info["published"]), ("Log rows", info["logs"])]):
        column.metric(label, value)
    a, b, d = st.columns(3)
    if a.button("Back up the database now", icon=":material/backup:"):
        path = c.act(lambda: maintenance.backup_database(c.engine()))
        if path:
            st.success(f"Saved to {path}")
    if b.button("Check database health", icon=":material/health_and_safety:"):
        result = c.act(lambda: maintenance.integrity_check(c.engine()))
        if result:
            (st.success if result == "ok" else st.error)(f"Integrity check: {result}")
    days = d.number_input("Delete logs older than (days)", 7, 3650, 90)
    if d.button("Clean old logs", icon=":material/delete_sweep:"):
        def run():
            with c.db() as s:
                return maintenance.prune_logs(s, int(days))
        removed = c.act(run)
        if removed is not None:
            st.success(f"{removed} old log row(s) removed. Jobs and posts are never touched.")


def render() -> None:
    c.header("Settings", "Everything here can be changed without touching code.")
    tabs = st.tabs(["Job discovery", "Schedule", "Automation", "AI model", "LinkedIn", "Canva", "Maintenance"])
    for tab, fn in zip(tabs, (_discovery_tab, _schedule_tab, _automation_tab, _ai_tab, _linkedin_tab, _canva_tab, _maintenance_tab)):
        with tab:
            fn()
