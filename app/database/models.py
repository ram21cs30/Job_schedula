"""Database tables.

All datetimes are stored in UTC. Convert to Asia/Kolkata only when showing them.
"""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.models.job import JobData

JOB_STATUSES = ("new", "reviewed", "posted", "expired", "rejected", "duplicate")
VERIFICATION_STATUSES = ("unverified", "verified", "failed")
SOURCE_TYPES = ("manual", "rss", "api", "career_page", "email_alert", "csv")
LOG_STATUSES = ("success", "error")


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class JobSource(Base):
    """Where jobs come from: manual form, an RSS feed, an API, and so on."""

    __tablename__ = "job_sources"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('manual','rss','api','career_page','email_alert','csv')",
            name="ck_source_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    source_type: Mapped[str] = mapped_column(String(20))
    base_url: Mapped[str | None] = mapped_column(String(500))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    jobs: Mapped[list["Job"]] = relationship(back_populates="source")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        # The same job id from the same source can be stored only once.
        UniqueConstraint("source_id", "external_id", name="uq_job_source_external"),
        CheckConstraint(
            "status IN ('new','reviewed','posted','expired','rejected','duplicate')",
            name="ck_job_status",
        ),
        CheckConstraint(
            "verification_status IN ('unverified','verified','failed')",
            name="ck_job_verification",
        ),
        Index("ix_jobs_fingerprint", "fingerprint"),
        Index("ix_jobs_normalized_url", "normalized_url"),
        Index("ix_jobs_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("job_sources.id"))
    external_id: Mapped[str | None] = mapped_column(String(200))

    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    location: Mapped[str | None] = mapped_column(String(500))
    work_mode: Mapped[str | None] = mapped_column(String(20))
    experience: Mapped[str | None] = mapped_column(String(100))
    salary: Mapped[str | None] = mapped_column(String(100))
    skills: Mapped[list] = mapped_column(JSON, default=list)
    description: Mapped[str | None] = mapped_column(Text)

    recruiter_email: Mapped[str | None] = mapped_column(String(200))
    application_email: Mapped[str | None] = mapped_column(String(200))
    application_link: Mapped[str | None] = mapped_column(String(1000))
    normalized_url: Mapped[str | None] = mapped_column(String(1000))
    company_website: Mapped[str | None] = mapped_column(String(500))

    # Used by duplicate detection (Phase 5).
    fingerprint: Mapped[str] = mapped_column(String(64))
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))

    status: Mapped[str] = mapped_column(String(20), default="new")
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")

    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    source: Mapped[JobSource] = relationship(back_populates="jobs")

    def to_job_data(self) -> JobData:
        """Convert to the plain object used by the AI generator."""
        return JobData(
            company=self.company,
            title=self.title,
            location=self.location,
            work_mode=self.work_mode,
            experience=self.experience,
            salary=self.salary,
            skills=list(self.skills or []),
            description=self.description,
            recruiter_email=self.recruiter_email,
            application_email=self.application_email,
            application_link=self.application_link,
            company_website=self.company_website,
            source=self.source.name if self.source else None,
            expiration_date=self.expires_at.date().isoformat() if self.expires_at else None,
        )


POST_STATUSES = (
    "draft", "generated", "pending_approval", "approved", "scheduled",
    "publishing", "published", "failed", "cancelled",
)  # fmt: skip
APPROVAL_STATUSES = ("pending", "approved", "rejected")
PLATFORMS = ("linkedin", "telegram", "whatsapp", "facebook", "instagram", "threads")


class GeneratedPost(Base):
    """One piece of post content for one platform. A roundup post lists several jobs."""

    __tablename__ = "generated_posts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','generated','pending_approval','approved','scheduled',"
            "'publishing','published','failed','cancelled')",
            name="ck_post_status",
        ),
        CheckConstraint(
            "approval_status IN ('pending','approved','rejected')", name="ck_post_approval"
        ),
        Index("ix_posts_job", "job_id"),
        Index("ix_posts_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))  # None for roundups
    job_ids: Mapped[list] = mapped_column(JSON, default=list)  # every job in the post
    platform: Mapped[str] = mapped_column(String(20), default="linkedin")
    style: Mapped[str] = mapped_column(String(30))
    cta_type: Mapped[str | None] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)  # what will be published
    ai_content: Mapped[str] = mapped_column(Text)  # what the AI produced, kept for comparison
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    warnings: Mapped[list] = mapped_column(JSON, default=list)  # [{level, code, message}]
    missing_info: Mapped[list] = mapped_column(JSON, default=list)
    model_name: Mapped[str | None] = mapped_column(String(100))
    image_path: Mapped[str | None] = mapped_column(String(500))
    image_alt: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending_approval")
    approval_status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    job: Mapped["Job | None"] = relationship()


QUEUE_STATUSES = ("scheduled", "publishing", "published", "failed", "cancelled")


class ScheduledPost(Base):
    """The publishing queue. One row per planned publication of a post."""

    __tablename__ = "scheduled_posts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled','publishing','published','failed','cancelled')",
            name="ck_queue_status",
        ),
        # A post can wait in the queue only once at a time, so it cannot be published twice.
        # Needs both dialect keywords: sqlite_where alone leaves Postgres with a plain (non-
        # partial) unique index, which then blocks scheduling a post again forever after its
        # first schedule entry is merely cancelled or has failed.
        Index(
            "uq_queue_active_post", "post_id", unique=True,
            sqlite_where=text("status IN ('scheduled','publishing')"),
            postgresql_where=text("status IN ('scheduled','publishing')"),
        ),
        Index("ix_queue_due", "status", "scheduled_for"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("generated_posts.id"))
    platform: Mapped[str] = mapped_column(String(20))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # UTC
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    outcome_unknown: Mapped[bool] = mapped_column(Boolean, default=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    post: Mapped["GeneratedPost"] = relationship()


class PublishedPost(Base):
    """History of what was really published. One row per post and platform, ever."""

    __tablename__ = "published_posts"
    __table_args__ = (UniqueConstraint("post_id", "platform", name="uq_published_post_platform"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("generated_posts.id"))
    queue_id: Mapped[int | None] = mapped_column(ForeignKey("scheduled_posts.id"))
    platform: Mapped[str] = mapped_column(String(20))
    method: Mapped[str] = mapped_column(String(10))  # 'api' or 'manual'
    external_id: Mapped[str | None] = mapped_column(String(200))  # for example a LinkedIn URN
    external_url: Mapped[str | None] = mapped_column(String(500))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    result: Mapped[str | None] = mapped_column(Text)

    post: Mapped["GeneratedPost"] = relationship()


class PostAnalytics(Base):
    """A snapshot of the numbers LinkedIn returned for one published post."""

    __tablename__ = "post_analytics"

    id: Mapped[int] = mapped_column(primary_key=True)
    published_id: Mapped[int] = mapped_column(ForeignKey("published_posts.id"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    impressions: Mapped[int | None] = mapped_column(Integer)
    unique_impressions: Mapped[int | None] = mapped_column(Integer)
    clicks: Mapped[int | None] = mapped_column(Integer)
    reactions: Mapped[int | None] = mapped_column(Integer)
    comments: Mapped[int | None] = mapped_column(Integer)
    shares: Mapped[int | None] = mapped_column(Integer)
    engagement: Mapped[float | None] = mapped_column()  # as returned by the API, 0 to 1
    source: Mapped[str] = mapped_column(String(10), default="api")  # 'api' or 'manual' (typed by you)


class OAuthCredential(Base):
    """Encrypted login tokens. Never shown in the dashboard or written to logs."""

    __tablename__ = "oauth_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), unique=True)
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scope: Mapped[str | None] = mapped_column(String(500))
    organization_id: Mapped[str | None] = mapped_column(String(50))
    organization_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class AICredential(Base):
    """Encrypted API keys for cloud AI providers (Groq, Gemini ...). Never shown in the dashboard."""

    __tablename__ = "ai_credentials"

    provider: Mapped[str] = mapped_column(String(30), primary_key=True)
    api_key_enc: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class CanvaBrandTemplate(Base):
    """One of several Brand Templates a post image can be autofilled into. One is picked at random per post."""

    __tablename__ = "canva_brand_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    template_id: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class MediaLibraryImage(Base):
    """Your own background photo, reused at random for post cards when Canva is not set up.

    The bytes live in this row, not on disk: Render's free tier wipes local files on every
    deploy, so a saved file path would go stale the next time this service redeploys.
    """

    __tablename__ = "media_library_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100), default="image/png")
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SystemSetting(Base):
    """Key/value settings edited from the dashboard (keywords, schedule, limits ...)."""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class ExecutionLog(Base):
    """One row per background task run (job collection, publishing, and so on)."""

    __tablename__ = "execution_logs"
    __table_args__ = (
        CheckConstraint("status IN ('success','error')", name="ck_log_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("job_sources.id"))
    task: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str | None] = mapped_column(Text)
    items_found: Mapped[int] = mapped_column(Integer, default=0)
    items_saved: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
