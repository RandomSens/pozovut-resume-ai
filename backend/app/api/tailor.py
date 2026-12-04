from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.db.models import Generation, Job, User
from app.db.session import get_db
from app.services import billing, checkup, export, resume, tailoring
from app.services.errors import NotFound, ServiceError

router = APIRouter(prefix="/api", tags=["tailor"])


def gen_out(g: Generation | None) -> dict | None:
    if not g:
        return None
    out = {"id": g.id, "type": g.type.value, "text": g.output_text,
           "created_at": g.created_at.isoformat() if g.created_at else None}
    if g.type.value == "diagnosis":
        out["questions"] = tailoring.extract_questions(g.output_text)
    return out


@router.post("/resume")
async def upload_resume(
    file: UploadFile | None = File(None), text: str | None = Form(None),
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db),
):
    if file is not None and file.filename:
        content = resume.extract_text(await file.read(resume.MAX_FILE_BYTES + 1), file.filename)
    elif text:
        content = resume.validate_text(text)
    else:
        raise ServiceError("Загрузите файл или вставьте текст резюме.")
    r = await tailoring.save_resume(db, user, content)
    return {"id": r.id, "preview": r.raw_text[:400], "chars": len(r.raw_text)}


@router.get("/resume")
async def get_resume(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await tailoring.get_resume(db, user)
    return {"text": r.raw_text if r else None, "extra_facts": r.extra_facts if r else None,
            "updated_at": r.updated_at.isoformat() if r else None}


@router.post("/resume/check")
async def check_resume(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Разбор сохранённого резюме без вакансии (первый — бесплатно)."""
    text = await checkup.check_resume(db, user)
    return {"text": text, "balance": await billing.balance(db, user)}


@router.delete("/resume/facts")
async def clear_facts(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await tailoring.clear_facts(db, user)
    return {"ok": True}


@router.delete("/resume")
async def delete_resume(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await tailoring.delete_resume(db, user)
    return {"ok": True}


class DiagnosisIn(BaseModel):
    vacancy: str = Field(min_length=3, max_length=100000, description="Скопированный текст вакансии (или ссылка hh)")


@router.post("/diagnosis")
async def diagnosis(body: DiagnosisIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    job, gen = await tailoring.diagnose(db, user, body.vacancy)
    return {"job": {"id": job.id, "title": job.title, "employer": job.employer}, "diagnosis": gen_out(gen)}


class TailorIn(BaseModel):
    job_id: int


@router.post("/tailor")
async def tailor(body: TailorIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r, c = await tailoring.tailor(db, user, body.job_id)
    job = await db.get(Job, body.job_id)
    return {"resume": gen_out(r), "cover": gen_out(c), "balance": await billing.balance(db, user),
            "revisions_left": tailoring.revisions_left(job)}


@router.get("/jobs")
async def jobs(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return [{"id": j.id, "title": j.title, "employer": j.employer, "created_at": j.created_at.isoformat()}
            for j in await tailoring.list_history(db, user)]


@router.get("/jobs/{job_id}")
async def job(job_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    gens = await tailoring.job_generations(db, user, job_id)
    if not gens:
        raise NotFound("Не найдено.")
    job = await db.get(Job, job_id)
    return {**{k: gen_out(v) for k, v in gens.items()}, "revisions_left": tailoring.revisions_left(job)}


class Answer(BaseModel):
    question: str = Field(max_length=500)
    answer: str = Field(max_length=1500)


class AnswersIn(BaseModel):
    answers: list[Answer] = Field(min_length=1, max_length=10)


@router.post("/jobs/{job_id}/answers")
async def answers(job_id: int, body: AnswersIn, user: User = Depends(current_user),
                  db: AsyncSession = Depends(get_db)):
    """Ответы на уточняющие вопросы → факты о кандидате → новый диагноз по этой вакансии."""
    _, gen = await tailoring.add_answers(db, user, job_id, [(a.question, a.answer) for a in body.answers])
    return {"diagnosis": gen_out(gen)}


@router.post("/jobs/{job_id}/interview")
async def interview(job_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    gen = await tailoring.interview(db, user, job_id)
    return {"gen": gen_out(gen), "balance": await billing.balance(db, user)}


class ReviseIn(BaseModel):
    wish: str = Field(min_length=3, max_length=500)


@router.post("/generations/{gen_id}/revise")
async def revise(gen_id: int, body: ReviseIn, user: User = Depends(current_user),
                 db: AsyncSession = Depends(get_db)):
    """Новая версия резюме/письма по пожеланию (бесплатно, лимит на вакансию)."""
    gen = await tailoring.revise(db, user, gen_id, body.wish)
    job = await db.get(Job, gen.job_id)
    return {"gen": gen_out(gen), "revisions_left": tailoring.revisions_left(job)}


@router.delete("/jobs/{job_id}")
async def delete_job(job_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await tailoring.delete_job(db, user, job_id)
    return {"ok": True}


@router.get("/generations/{gen_id}/docx")
async def gen_docx(gen_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    g = await db.get(Generation, gen_id)
    if not g or g.user_id != user.id:
        raise NotFound("Не найдено.")
    name = {"resume": "rezume", "cover": "soprovoditelnoe", "diagnosis": "diagnoz",
            "interview": "sobesedovanie"}[g.type.value]
    text = export.split_resume(g.output_text)[0] if g.type.value == "resume" else g.output_text
    return Response(export.markdown_to_docx(text),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="pozovut-{name}-{g.id}.docx"'})
