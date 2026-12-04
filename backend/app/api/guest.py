from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.services import checkup, resume
from app.services.errors import ServiceError

router = APIRouter(prefix="/api/guest", tags=["guest"])


@router.post("/check")
async def guest_check(
    request: Request,
    consent: bool = Form(False),
    text: str | None = Form(None),
    vacancy: str | None = Form(None, max_length=100000),
    file: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
):
    """Без входа: резюме (+ вакансия) → диагноз или разбор резюме. Ничего не сохраняем."""
    if not consent:
        raise ServiceError("Подтвердите согласие на обработку персональных данных.")
    if file is not None and file.filename:
        content = resume.extract_text(await file.read(resume.MAX_FILE_BYTES + 1), file.filename)
    elif text:
        content = text
    else:
        raise ServiceError("Загрузите файл или вставьте текст резюме.")
    ip = request.client.host if request.client else "unknown"
    return await checkup.guest(db, checkup.client_key(ip), content, vacancy)
