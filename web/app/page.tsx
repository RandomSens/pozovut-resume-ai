import Link from "next/link";
import { Mark } from "@/components/Logo";
import { PricesTable } from "@/components/PricesTable";
import { RefCapture } from "@/components/RefCapture";
import { BRAND } from "@/lib/brand";
import { credits, TARIFFS } from "@/lib/site";

export default function Landing() {
  return (
    <>
      <RefCapture />

      {/* 1. Первый экран — вариант A */}
      <section className="container lp-hero">
        <div>
          <span className="badge">Для откликов на hh.ru и любые другие сайты</span>
          <h1>
            Одно резюме на&nbsp;всё&nbsp;— и&nbsp;тишина. Под&nbsp;вакансию&nbsp;— <em>позовут.</em>
          </h1>
          <p className="lead">
            Кидаешь резюме и&nbsp;текст вакансии. Бот переставит акценты, заговорит языком требований и&nbsp;напишет
            сопроводительное. Только из&nbsp;того, что у&nbsp;тебя реально было.
          </p>
          <div className="cta-row">
            <a className="btn" href={BRAND.botUrl}>
              <Mark size={16} color="#fff" /> Открыть бота
            </a>
            <span className="muted">{credits(TARIFFS.freeCredits)} в подарок, без карты</span>
          </div>
          <p style={{ marginTop: 18, fontSize: 15 }}>
            <Link href="/check">Или проверь резюме на сайте — без регистрации →</Link>
          </p>
        </div>

        <figure className="lp-doc" aria-label="Пример: фрагмент резюме до и после адаптации">
          <div className="lp-doc-vac">
            <strong>Вакансия:</strong> Backend-разработчик, Python
            <span className="req">FastAPI</span>
            <span className="req">PostgreSQL</span>
            <span className="req miss">Docker</span>
          </div>
          <div className="lp-pane before">
            <div className="lp-pane-label"><span>Было</span><span>одно на все вакансии</span></div>
            <div className="role">Программист, ООО «Логистик Софт», 2023 — н.в.</div>
            <ul>
              <li>Писал бэкенд для склада</li>
              <li>Делал запросы к базе, отчёт стал строиться за 3 секунды вместо 40</li>
              <li>Писал тесты</li>
            </ul>
            <div className="skills">Навыки: Excel, Python, Git, постгрес, FastAPI</div>
          </div>
          <div className="lp-pane">
            <div className="lp-pane-label"><span className="ink">Стало</span><span>под эту вакансию</span></div>
            <div className="role"><span className="ins">Python-разработчик (backend)</span>, ООО «Логистик Софт», 2023 — н.в.</div>
            <ul>
              <li><span className="ins">Ускорил отчёт по остаткам с 40 до 3 секунд</span> — оптимизировал запросы к <span className="ins">PostgreSQL</span></li>
              <li><span className="ins">Разработал</span> бэкенд складского учёта на <span className="ins">Python (FastAPI)</span></li>
              <li><span className="ins">Покрыл код тестами</span></li>
            </ul>
            <div className="skills">Навыки: <span className="ins">Python, FastAPI, PostgreSQL</span>, Git, Excel</div>
          </div>
          <figcaption className="lp-gap">
            <b>Docker</b>
            <span>в резюме нет — не дописываем. Честно скажем в письме, что готов разобраться.</span>
          </figcaption>
        </figure>
      </section>

      {/* 2. Почему не зовут */}
      <section className="container section lp-why">
        <div className="lp-why-story">
          <h2>600 откликов с&nbsp;одним резюме. Ответов&nbsp;— <span className="accent">0</span>.</h2>
          <p className="muted">Это история создателя сервиса. Резюме было нормальным — просто одним на всё.</p>
        </div>
        <ol className="lp-why-list">
          <li>
            <strong>Нет слов из вакансии.</strong> Поиск hh.ru и фильтры рекрутера ищут по ключевым словам. Написал
            «постгрес» вместо «PostgreSQL» — тебя не нашли.
          </li>
          <li>
            <strong>Главное спрятано.</strong> Нужный вакансии опыт — третьим пунктом во втором месте работы. Рекрутер
            туда не дочитывает.
          </li>
          <li>
            <strong>Обязанности вместо результатов.</strong> «Писал тесты» звучит как у всех. «Ускорил отчёт с 40 до 3
            секунд» — уже нет.
          </li>
        </ol>
      </section>

      {/* 3. Как работает — лента шагов, не карточки */}
      <section id="how" className="container section">
        <h2>Как работает</h2>
        <ol className="lp-steps">
          <li>
            <span className="n">01</span>
            <div>
              <h3>Кидаешь резюме</h3>
              <p>PDF, DOCX или просто текстом. Один раз — дальше работаем с ним под любые вакансии.</p>
            </div>
          </li>
          <li>
            <span className="n">02</span>
            <div>
              <h3>Даёшь вакансию</h3>
              <p>
                Копируешь страницу вакансии с hh.ru или любого сайта — лишнее уберём сами. Или выбираешь из{" "}
                <Link href="/vacancies">подборки</Link> с процентом совпадения.
              </p>
            </div>
          </li>
          <li>
            <span className="n">03</span>
            <div>
              <h3>Получаешь резюме и письмо</h3>
              <p>
                Сначала диагноз: почему могут отсеять. Потом — резюме под эту вакансию в DOCX и сопроводительное.
                Откликаешься сам.
              </p>
            </div>
          </li>
        </ol>
      </section>

      {/* 4. Что именно меняется */}
      <section className="container section">
        <h2>Что именно меняется</h2>
        <div className="lp-changes" role="table" aria-label="Что меняется в резюме">
          <div className="row-h" role="row">
            <span role="columnheader">Что</span>
            <span role="columnheader">Было</span>
            <span role="columnheader">Стало</span>
          </div>
          {[
            ["Порядок навыков", "Excel, Python, Git, постгрес", "Python, PostgreSQL, Git, Excel — сначала то, что ищут"],
            ["Слова из вакансии", "«делал бэкенд»", "«разработал REST API на FastAPI» — если это правда было"],
            ["Формулировки", "«писал тесты»", "«покрыл код тестами» — действие и результат"],
            ["Сопроводительное", "«Прошу рассмотреть мою кандидатуру»", "2–3 совпадения с требованиями и честно — чего нет"],
            ["Теги для hh.ru", "—", "до 15 тегов из твоих навыков, в написании вакансии"],
          ].map(([what, before, after]) => (
            <div className="row-b" role="row" key={what}>
              <strong role="cell">{what}</strong>
              <span role="cell" className="was">{before}</span>
              <span role="cell">{after}</span>
            </div>
          ))}
        </div>
      </section>

      {/* 5. Честность */}
      <section className="lp-honest">
        <div className="container section lp-honest-in">
          <h2>Ничего не выдумываем. И&nbsp;проверяем, что не&nbsp;выдумали.</h2>
          <div className="lp-honest-list">
            <p>
              Каждый факт в готовом резюме и письме сверяется с твоим исходным резюме. Навык, которого у тебя нет, в
              резюме не попадёт — даже если вакансия очень его хочет.
            </p>
            <p>
              Не хватает требования — так и скажем в диагнозе. И подскажем, что с этим делать: пет-проект, курс или
              честная фраза в письме.
            </p>
            <p>
              Опыт есть, но не записан? Ответь на пару уточняющих вопросов — и он станет частью резюме. С твоих слов, а не
              с наших.
            </p>
          </div>
        </div>
      </section>

      {/* 6. Тарифы — простая таблица */}
      <section className="container section" id="pricing">
        <h2>Тарифы</h2>
        <PricesTable />
        <p className="muted" style={{ marginTop: 14 }}>
          Диагноз — {credits(TARIFFS.costs.diagnosis)}, адаптация — {credits(TARIFFS.costs.adaptation)}, подготовка к
          собеседованию — {credits(TARIFFS.costs.interview)}. Оплата по СБП, разовая, без автопродления.{" "}
          <Link href="/pricing">Подробнее</Link>
        </p>
      </section>

      {/* 7. FAQ */}
      <section className="container section lp-faq">
        <h2>Вопросы</h2>
        <details>
          <summary>Что с моими персональными данными?</summary>
          <p>
            Резюме хранится на серверах в России (152-ФЗ) и используется только для твоих адаптаций. Удалить всё можно
            одной кнопкой в кабинете или командой /delete в боте. Проверка на сайте без регистрации ничего не сохраняет.
          </p>
        </details>
        <details>
          <summary>Только для hh.ru?</summary>
          <p>
            Нет. Вставь текст вакансии с любого сайта — hh.ru, SuperJob, Хабр Карьера, сайт компании. А ещё можно
            подобрать вакансии из базы «Работа России» прямо у нас.
          </p>
        </details>
        <details>
          <summary>Сколько это занимает?</summary>
          <p>Диагноз — около 30 секунд. Резюме и письмо с проверкой каждого факта — около минуты.</p>
        </details>
        <details>
          <summary>Вы откликаетесь за меня?</summary>
          <p>Нет. Мы готовим резюме и письмо, откликаешься ты сам — так честнее и для тебя, и для работодателя.</p>
        </details>
        <details>
          <summary>Чем это лучше, чем попросить чат-бот?</summary>
          <p>
            Обычный чат-бот охотно допишет тебе опыт, которого не было. Мы сверяем каждый факт с исходным резюме и
            вычищаем выдуманное — а резюме отдаём в формате, который можно сразу отправлять.
          </p>
        </details>
      </section>

      {/* финальный призыв */}
      <section className="container lp-final">
        <h2>Следующий отклик — уже под вакансию.</h2>
        <div className="cta-row">
          <a className="btn" href={BRAND.botUrl}><Mark size={16} color="#fff" /> Открыть бота</a>
          <Link className="btn secondary" href="/check">Проверить резюме на сайте</Link>
        </div>
      </section>
    </>
  );
}
