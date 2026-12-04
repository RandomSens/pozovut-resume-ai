import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _enum(cls: type[enum.Enum]) -> Enum:
    return Enum(cls, native_enum=False, length=32, values_callable=lambda e: [m.value for m in e])


class Base(DeclarativeBase):
    pass


class Plan(str, enum.Enum):
    free = "free"
    active_search = "active_search"  # устаревший тариф, только для старых записей
    pro = "pro"
    premium = "premium"


class GenType(str, enum.Enum):
    diagnosis = "diagnosis"
    resume = "resume"
    cover = "cover"
    interview = "interview"


class PayMethod(str, enum.Enum):
    sbp = "sbp"
    stars = "stars"


class Product(str, enum.Enum):
    sub_active_search = "sub_active_search"  # устаревшие — для истории платежей
    pack_25 = "pack_25"
    pro_1m = "pro_1m"
    pro_6m = "pro_6m"
    premium_1m = "premium_1m"
    premium_6m = "premium_6m"
    pack_50 = "pack_50"


class PayStatus(str, enum.Enum):
    pending = "pending"
    succeeded = "succeeded"
    canceled = "canceled"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    referred_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    referral_code: Mapped[str] = mapped_column(String(16), unique=True)
    free_tailorings_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    plan: Mapped[Plan] = mapped_column(_enum(Plan), default=Plan.free, server_default=Plan.free.value)
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    credits: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # не сгорают
    sub_credits: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # сгорают в конце периода
    sub_period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    free_checks_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    pd_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_email: Mapped[str | None] = mapped_column(String(254))  # для чека 54-ФЗ


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    raw_text: Mapped[str] = mapped_column(Text)
    # ответы кандидата на уточняющие вопросы диагноза — такой же источник фактов, как само резюме
    extra_facts: Mapped[str | None] = mapped_column(Text)
    parsed_json: Mapped[dict | None] = mapped_column(JSONType)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    hh_vacancy_id: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(512))
    employer: Mapped[str | None] = mapped_column(String(512))
    raw_json: Mapped[dict] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Generation(Base):
    __tablename__ = "generations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    type: Mapped[GenType] = mapped_column(_enum(GenType))
    output_text: Mapped[str] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_rub: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # SET NULL: при удалении данных пользователя платёж остаётся для бухучёта
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="yookassa")
    provider_payment_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    amount_rub: Mapped[int] = mapped_column(Integer)
    status: Mapped[PayStatus] = mapped_column(_enum(PayStatus), default=PayStatus.pending)
    method: Mapped[PayMethod] = mapped_column(_enum(PayMethod))
    product: Mapped[Product] = mapped_column(_enum(Product))
    idempotence_key: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Referral(Base):
    __tablename__ = "referrals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    referrer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    referee_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    reward_granted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LlmUsage(Base):
    """Расход LLM вне генераций по вакансиям: гостевой диагноз, проверка резюме, классификатор.

    Только метрики, без текстов: для статистики расходов и лимитов гостей.
    """

    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    client_key: Mapped[str | None] = mapped_column(String(64), index=True)  # хэш IP гостя
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_rub: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class BotState(Base):
    """Состояние диалога бота (aiogram FSM): переживает перезапуски, в отличие от памяти процесса."""

    __tablename__ = "bot_states"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(128))
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
