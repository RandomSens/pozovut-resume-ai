from app.services import llm
from tests.conftest import VACANCY, set_user


async def _tailored(c):
    await set_user(c.tg_id, credits=lambda n: n + 10)
    jid = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()["job"]["id"]
    return jid, (await c.post("/api/tailor", json={"job_id": jid})).json()


async def test_revise_limit_and_free(user_client):
    c = user_client
    jid, t = await _tailored(c)
    assert t["revisions_left"] == 3
    total = t["balance"]["total"]
    gid = t["resume"]["id"]
    for left in (2, 1, 0):
        r = (await c.post(f"/api/generations/{gid}/revise", json={"wish": "короче"})).json()
        assert r["revisions_left"] == left and r["gen"]["type"] == "resume"
        gid = r["gen"]["id"]
    r = await c.post(f"/api/generations/{t['cover']['id']}/revise", json={"wish": "официальнее"})
    assert r.status_code == 400 and "закончились" in r.json()["detail"]
    # правки не списывают адаптации, а /jobs отдаёт последнюю версию
    me = (await c.get("/api/me")).json()
    assert me["balance"]["total"] == total
    job = (await c.get(f"/api/jobs/{jid}")).json()
    assert job["resume"]["id"] == gid and job["revisions_left"] == 0


async def test_revise_goes_through_audit(user_client, monkeypatch):
    c = user_client
    _, t = await _tailored(c)
    systems = []
    orig = llm.FakeProvider.complete

    async def spy(self, system, user, temperature=0.3):
        systems.append(system)
        return await orig(self, system, user, temperature)

    monkeypatch.setattr(llm.FakeProvider, "complete", spy)
    await c.post(f"/api/generations/{t['cover']['id']}/revise", json={"wish": "добавь, что я знаю Kubernetes"})
    assert any("ПРАВКА ПО ПОЖЕЛАНИЮ" in s for s in systems) and any("ПРОВЕРКА ФАКТОВ" in s for s in systems)


async def test_revise_rejects_bad_targets(user_client, client):
    c = user_client
    d = (await c.post("/api/diagnosis", json={"vacancy": VACANCY})).json()
    assert (await c.post(f"/api/generations/{d['diagnosis']['id']}/revise", json={"wish": "короче"})).status_code == 404
    assert (await c.post(f"/api/generations/{d['diagnosis']['id']}/revise", json={"wish": ""})).status_code == 422
    _, t = await _tailored(c)
    client.cookies.clear()
    await client.post("/api/auth/dev", json={"tg_id": 99123})
    r = await client.post(f"/api/generations/{t['resume']['id']}/revise", json={"wish": "короче"})
    assert r.status_code == 404


async def test_cover_revision_has_no_service_notes(user_client, monkeypatch):
    c = user_client
    _, t = await _tailored(c)
    orig = llm.FakeProvider.complete

    async def noisy(self, system, user, temperature=0.3):
        r = await orig(self, system, user, temperature)
        if "ПРАВКА ПО ПОЖЕЛАНИЮ" in system:
            r.text += "\n\nНе добавлено: Kubernetes — этого нет в вашем резюме.\n- По вашему пожеланию: короче"
        return r

    monkeypatch.setattr(llm.FakeProvider, "complete", noisy)
    r = (await c.post(f"/api/generations/{t['cover']['id']}/revise", json={"wish": "добавь Kubernetes"})).json()
    assert "Не добавлено" not in r["gen"]["text"] and "По вашему пожеланию" not in r["gen"]["text"]
