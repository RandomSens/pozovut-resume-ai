from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    env: str = "dev"  # dev | prod
    bot_token: str = ""
    bot_username: str = "pozovut_bot"
    database_url: str = "postgresql+asyncpg://pozovut:pozovut@localhost:5432/pozovut"
    jwt_secret: str = "change-me"
    jwt_ttl_days: int = 30
    public_base_url: str = "http://localhost:3000"
    admin_tg_id: int = 0

    # LLM
    llm_provider: str = "gigachat"  # gigachat | fake
    gigachat_credentials: str = ""
    gigachat_scope: str = "GIGACHAT_API_PERS"
    gigachat_model: str = "GigaChat-2-Max"
    gigachat_verify_ssl: bool = True
    # корневой сертификат НУЦ Минцифры (https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt),
    # API GigaChat подписан им; системные хранилища его не знают
    gigachat_ca_bundle_file: str = str(Path(__file__).resolve().parent.parent / "certs" / "russian_trusted_root_ca.pem")
    llm_cost_per_1k_tokens_rub: float = 1.5
    llm_timeout_s: int = 120
    # одновременных запросов к LLM на процесс; у GIGACHAT_API_PERS лимит — 1 поток
    llm_max_concurrency: int = 1

    # hh.ru
    hh_app_token: str = ""  # токен приложения с dev.hh.ru (анонимный доступ закрыт)
    hh_user_agent: str = "Pozovut/1.0 (support@pozovut.ru)"

    # ЮKassa
    yookassa_shop_id: str = ""
    yookassa_secret_key: str = ""
    yookassa_vat_code: int = 1  # 1 = без НДС (типично для ИП на УСН)
    yookassa_tax_system_code: int | None = None

    # Тарифы: кредиты. Цены как у рынка (Matchly), объём кредитов — под нашу себестоимость
    # (GigaChat-2-Max ≈ 0,65 ₽ / 1000 токенов: диагноз ≈ 3 ₽, адаптация ≈ 6 ₽).
    free_credits: int = 5       # дарим при регистрации
    free_checks: int = 1        # бесплатных проверок резюме без вакансии
    cost_diagnosis: int = 1
    cost_adaptation: int = 3    # резюме + письмо + проверка фактов
    cost_interview: int = 1
    cost_check: int = 2
    sub_period_days: int = 30   # кредиты подписки обновляются раз в период
    pro_price_1m: int = 390
    pro_price_6m: int = 1790
    pro_credits: int = 120      # в месяц
    premium_price_1m: int = 690
    premium_price_6m: int = 3190
    premium_credits: int = 300  # в месяц
    pack_price_rub: int = 150   # докупка — только при активной подписке
    pack_credits: int = 50
    referral_reward_credits: int = 10

    rate_limit_per_minute: int = 10
    guest_daily_per_client: int = 2   # гостевых проверок в сутки с одного IP
    guest_daily_total: int = 300      # потолок гостевых проверок в сутки на весь сервис
    revisions_per_job: int = 3  # бесплатных правок по пожеланию на одну вакансию
    max_resume_chars: int = 30000

    @property
    def is_dev(self) -> bool:
        return self.env == "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
