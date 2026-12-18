"""Your own background photos, reused at random for post cards. See app/services/media/library.py."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import Engine

from app.api.security import auth_guard
from app.database.session import get_engine, get_session
from app.services.media import library

router = APIRouter(prefix="/api/media-library", tags=["media-library"], dependencies=[Depends(auth_guard)])


def _out(row: library.MediaLibraryImage) -> dict:
    return {"id": row.id, "filename": row.filename, "url": f"/api/media-library/{row.id}/file"}


@router.get("")
def list_images(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return [_out(row) for row in library.list_images(s)]


@router.post("", status_code=201)
def upload_image(file: UploadFile = File(...), engine: Engine = Depends(get_engine)):
    data = file.file.read(library.MAX_IMAGE_BYTES + 1)
    with get_session(engine) as s:
        try:
            row = library.add_image(s, data, file.filename or "image.png")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _out(row)


@router.delete("/{image_id}")
def remove_image(image_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        if not library.remove_image(s, image_id):
            raise HTTPException(status_code=404, detail="Image not found.")
    return {"removed": True}


@router.get("/{image_id}/file")
def get_image_file(image_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        row = s.get(library.MediaLibraryImage, image_id)
        path = Path(row.path).resolve() if row else None
    root = library.LIBRARY_DIR.resolve()
    if path is None or not path.is_file() or root not in path.parents:
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})
