"""One place that turns service errors into clear JSON answers: {"detail": "...", "code": "..."}."""

import json
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.database.repository import DuplicateJobError
from app.services.ai_content.base import AIProviderError
from app.services.ai_content.posts import ApprovalBlocked, PostError, PostExistsError, PostLockedError
from app.services.linkedin.client import LinkedInAPIError
from app.services.linkedin.credentials import NeedsReauthorization
from app.services.linkedin.crypto import EncryptionNotConfigured
from app.services.linkedin.oauth import OAuthError
from app.services.job_processing.manual import ConfirmationRequired, JobProtectedError
from app.services.scheduling.queue import ScheduleError

logger = logging.getLogger(__name__)

STATUS = {
    LookupError: 404,
    ValueError: 422,
    PostError: 400,
    PostExistsError: 409,
    PostLockedError: 409,
    ApprovalBlocked: 409,
    ScheduleError: 409,
    ConfirmationRequired: 400,
    JobProtectedError: 409,
    DuplicateJobError: 409,
    NeedsReauthorization: 400,
    EncryptionNotConfigured: 400,
    OAuthError: 400,
    LinkedInAPIError: 502,
    AIProviderError: 503,
}


def register(app: FastAPI) -> None:
    def make_handler(status: int):
        async def handler(_request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse(status_code=status, content={"detail": str(exc), "code": type(exc).__name__})

        return handler

    for exc_type, status in STATUS.items():
        app.add_exception_handler(exc_type, make_handler(status))

    @app.exception_handler(ValidationError)
    async def validation_handler(_request: Request, exc: ValidationError) -> JSONResponse:
        detail = json.loads(exc.json(include_url=False, include_context=False))
        return JSONResponse(status_code=422, content={"detail": detail, "code": "ValidationError"})

    @app.exception_handler(Exception)
    async def unexpected(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error in the API (%s)", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Something went wrong. See logs/app.log.", "code": "ServerError"})
