from app.services.tailoring import extract_questions
from tests.conftest import VACANCY, set_user


def test_extract_questions():
    md = ("## Что сделать\n- x\n\n## Вопросы, которые усилят резюме\n1. **Работали** ли вы с Docker?\n"
          "2) Сколько пользователей было у сервиса?\n- Были ли пет-проекты?\n\n## Другое\n1. не вопрос")
    assert extract_questions(md) == ["Работали ли вы с Docker?", "Сколько пользователей было у сервиса?",
                                     "Были ли пет-проекты?"]
    assert extract_questions("## Вопросы, которые усилят резюме\nВопросов нет.") == []
    assert extract_questions("без раздела") == []


async def test_answers_become_facts_and_allow_retailor(user_client):
    c = user_client
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    jid = d["job"]["id"]
    assert d["diagnosis"]["questions"][0].startswith("Работали ли вы с Kubernetes")
    await set_user(c.tg_id, credits=10)
    first = (await c.post("/api/tailor", json={"job_id": jid})).json()
    assert first["balance"]["total"] == 7

    # пустые ответы не принимаем
    r = await c.post(f"/api/jobs/{jid}/answers", json={"answers": [{"question": "Q?", "answer": "  "}]})
    assert r.status_code == 400

    r = await c.post(f"/api/jobs/{jid}/answers", json={"answers": [
        {"question": "Работали ли вы с Kubernetes?", "answer": "Да, поднимал minikube в пет-проекте"},
        {"question": "Сколько пользователей?", "answer": ""},
    ]})
    assert r.status_code == 200 and "Покрытие" in r.json()["diagnosis"]["text"]
    facts = (await c.get("/api/resume")).json()["extra_facts"]
    assert "minikube" in facts and "Сколько пользователей" not in facts

    # уточнения изменили резюме → адаптация генерируется заново и списывается
    second = (await c.post("/api/tailor", json={"job_id": jid})).json()
    assert second["resume"]["id"] != first["resume"]["id"]
    assert second["balance"]["total"] == 4  # пересчёт диагноза по ответам — бесплатно
    # а повторный клик без изменений — снова бесплатно
    third = (await c.post("/api/tailor", json={"job_id": jid})).json()
    assert third["resume"]["id"] == second["resume"]["id"] and third["balance"]["total"] == 4

    assert (await c.delete("/api/resume/facts")).status_code == 200
    assert (await c.get("/api/resume")).json()["extra_facts"] is None


async def test_facts_reach_llm(user_client, monkeypatch):
    from app.services import llm

    seen = []
    orig = llm.FakeProvider.complete

    async def spy(self, system, user, temperature=0.3):
        seen.append(user)
        return await orig(self, system, user, temperature)

    c = user_client
    jid = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()["job"]["id"]
    body = {"answers": [{"question": "Docker?", "answer": "Да, docker-compose"}]}
    await c.post(f"/api/jobs/{jid}/answers", json=body)
    monkeypatch.setattr(llm.FakeProvider, "complete", spy)
    await c.post("/api/tailor", json={"job_id": jid})
    assert seen and all("docker-compose" in u for u in seen)
