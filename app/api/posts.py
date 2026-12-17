"""Post endpoints: write, edit, approve, reject, regenerate, image, copy to another platform."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import Engine, select

from app.api.schemas import PostOut, post_out
from app.api.security import auth_guard
from app.database import repository as repo
from app.database.models import GeneratedPost, Job
from app.database.session import get_engine, get_session
from app.services.ai_content import posts
from app.services.ai_content.settings import provider_from_settings
from app.services.ai_content.styles import STYLES
from app.services.media import service as media_service
from app.services.media.cards import chromium_available
from app.services.scheduling import publishing

router = APIRouter(prefix="/api/posts", tags=["posts"], dependencies=[Depends(auth_guard)])

MEDIA_ROOT = media_service.MEDIA_DIR  # image files are served only from here


class GenerateBody(BaseModel):
    job_id: int
    style: str | None = None
    platform: str = "linkedin"


class RoundupBody(BaseModel):
    job_ids: list[int] = Field(min_length=2, max_length=posts.MAX_ROUNDUP_JOBS)
    platform: str = "linkedin"


class EditBody(BaseModel):
    content: str


class ApproveBody(BaseModel):
    override: bool = False


class RegenerateBody(BaseModel):
    style: str | None = None


class CloneBody(BaseModel):
    platform: str


class MarkPublishedBody(BaseModel):
    url: str | None = None


@router.get("/styles")
def list_styles():
    return [{"key": s.key, "label": s.label, "per_job": s.per_job} for s in STYLES.values()]


@router.get("", response_model=list[PostOut])
def list_posts(
    status: str | None = None,
    platform: str | None = None,
    job_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    engine: Engine = Depends(get_engine),
):
    with get_session(engine) as s:
        query = select(GeneratedPost).order_by(GeneratedPost.created_at.desc(), GeneratedPost.id.desc())
        if status:
            query = query.where(GeneratedPost.status == status)
        if platform:
            query = query.where(GeneratedPost.platform == platform)
        if job_id is not None:
            query = query.where(GeneratedPost.job_id == job_id)
        return [post_out(s, p) for p in s.scalars(query.limit(limit))]


@router.get("/{post_id}", response_model=PostOut)
def get_post(post_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        post = s.get(GeneratedPost, post_id)
        if post is None:
            raise LookupError(f"Post {post_id} not found")
        return post_out(s, post)


@router.post("", response_model=PostOut, status_code=201)
def generate(body: GenerateBody, engine: Engine = Depends(get_engine)):
    """Writes a post with the local AI. This can take up to a minute on a computer without a GPU."""
    provider = provider_from_settings(engine)
    with get_session(engine) as s:
        job = repo.get_job(s, body.job_id)
        if job is None:
            raise LookupError(f"Job {body.job_id} not found")
        return post_out(s, posts.generate_for_job(s, job, provider, style=body.style, platform=body.platform))


@router.post("/roundup", response_model=PostOut, status_code=201)
def roundup(body: RoundupBody, engine: Engine = Depends(get_engine)):
    provider = provider_from_settings(engine)
    with get_session(engine) as s:
        found = [s.get(Job, i) for i in body.job_ids]
        missing = [i for i, j in zip(body.job_ids, found) if j is None]
        if missing:
            raise LookupError(f"Jobs not found: {missing}")
        return post_out(s, posts.generate_roundup(s, found, provider, platform=body.platform))


@router.patch("/{post_id}", response_model=PostOut)
def edit(post_id: int, body: EditBody, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return post_out(s, posts.edit_post(s, post_id, body.content))


@router.post("/{post_id}/approve", response_model=PostOut)
def approve(post_id: int, body: ApproveBody | None = None, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return post_out(s, posts.approve_post(s, post_id, override=bool(body and body.override)))


@router.post("/{post_id}/reject", response_model=PostOut)
def reject(post_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return post_out(s, posts.reject_post(s, post_id))


@router.post("/{post_id}/regenerate", response_model=PostOut)
def regenerate(post_id: int, body: RegenerateBody | None = None, engine: Engine = Depends(get_engine)):
    provider = provider_from_settings(engine)
    with get_session(engine) as s:
        return post_out(s, posts.regenerate_post(s, post_id, provider, style=body.style if body else None))


@router.post("/{post_id}/clone", response_model=PostOut, status_code=201)
def clone(post_id: int, body: CloneBody, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return post_out(s, posts.clone_to_platform(s, post_id, body.platform))


@router.post("/{post_id}/mark-published", response_model=PostOut)
def mark_published(post_id: int, body: MarkPublishedBody | None = None, engine: Engine = Depends(get_engine)):
    """You published it yourself (copy and paste). Recorded so it is never posted again."""
    with get_session(engine) as s:
        publishing.mark_published_manually(s, post_id, body.url if body else None)
        return post_out(s, s.get(GeneratedPost, post_id))


# ---------- images ----------


@router.post("/{post_id}/image", response_model=PostOut)
def create_image(post_id: int, engine: Engine = Depends(get_engine)):
    if not chromium_available():
        raise posts.PostError("Image cards need Chromium. Run: python -m playwright install chromium")
    with get_session(engine) as s:
        return post_out(s, media_service.attach_image(s, post_id))


@router.delete("/{post_id}/image", response_model=PostOut)
def remove_image(post_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return post_out(s, media_service.remove_image(s, post_id))


@router.get("/{post_id}/image")
def get_image(post_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        post = s.get(GeneratedPost, post_id)
        path = Path(post.image_path).resolve() if post and post.image_path else None
    root = Path(MEDIA_ROOT).resolve()
    if path is None or not path.is_file() or root not in path.parents:
        raise HTTPException(status_code=404, detail="No image for this post.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
