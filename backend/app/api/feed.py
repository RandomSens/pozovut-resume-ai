from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.api.tailor import gen_out
from app.db.models import User
from app.db.session import get_db
from app.services import feed, tailoring
from app.services.errors import ServiceError

router = APIRouter(prefix="/api/feed", tags=["feed"])


@router.get("")
async def get_feed(q: str = "", region: str = "", remote: bool = False, page: int = 0,
                   user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Вакансии «Работы России» под резюме, по убыванию совпадения. Бесплатно: без LLM."""
    resume = await tailoring.get_resume(db, user)
    if not resume:
        raise ServiceError("Сначала загрузите резюме — подберём вакансии под него.")
    source = tailoring.resume_source(resume)
    default = feed.guess_query(source)
    query = q.strip() or default
    if not query:
        return {"query": "", "default_query": None, "total": 0, "page": 0, "has_more": False, "items": [],
                "regions": list(feed.REGIONS)}
    code = feed.REGIONS.get(region) if region else None
    result = await feed.feed(source, query, code, remote, max(0, min(page, 50)))
    return {**result, "default_query": default, "regions": list(feed.REGIONS)}


class FeedDiagnosisIn(BaseModel):
    company_code: str = Field(max_length=20)
    vacancy_id: str = Field(max_length=40)


@router.post("/diagnosis")
async def diagnosis(body: FeedDiagnosisIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    job, gen = await tailoring.diagnose_from_feed(db, user, body.company_code, body.vacancy_id)
    return {"job": {"id": job.id, "title": job.title, "employer": job.employer}, "diagnosis": gen_out(gen)}
