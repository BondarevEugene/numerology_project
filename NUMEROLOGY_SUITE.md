# Numerology — развёртывание двух веб-разделов на существующем сервисе

Существующий NumerologyPortal остаётся на корневом адресе `/`, но получает
новую чёрно-золотую главную Numerology и личный кабинет `/cabinet`. Учётные
записи, SQLite-том и старая ссылка из бота сохраняются. Ранее сохранённые
маршруты видны в архиве `/graph` только для чтения; новые маршруты не создаются. Восстановленный
из PR #65 калькулятор Genesis HR v8.2 доступен отдельным путём
`/numerology/` в том же WSGI процессе: дата, психоматрица, символический
архетип, совместимость дат, PDF. Ссылки между разделами двусторонние.
Устаревший сайт целиком не запускается: экспериментальные страницы, архивные
БД, старый Nexus, почта, админка, эквайринг и прежний Neon-контур не включены.
Не меняются и не читаются персональные данные старой БД. Старый сайт и его
новый кабинет на master остаются исходниками для следующего этапа.
Формула архивного калькулятора отдельно обозначена в документации #65;
она отличается от архетипа Telegram. Это два символических редакционных
подхода, не психологическая диагностика.

## Перед активацией на Railway

1. Не создавать новый платный сервис. Текущие NumerologyPortal и
   NumerologicsBot остаются живыми; GEN-OS независим.
2. После восстановления бесплатной квоты и согласованного merge проверить
   полный CI, включая тесты бота, Docker build и совместный маршрут.
3. Сделать и проверить приватную резервную копию тома /data, проверить
   доступ UID 65534 к существующей рабочей БД. Не менять права рекурсивно
   и не сбрасывать том. Не использовать архивные БД/секреты из Git.
4. Только после проверки согласовать изменение конфигурации
   существующего NumerologyPortal: корень репозитория, Dockerfile.numerology-suite,
   стартовая команда из Dockerfile (старый Railway startCommand указывает
   на прежний /app/.venv и должен быть заменён), healthcheck /, прежний
   домен, /data и конфигурация DATABASE/SECRET/INVITE без изменений.
   Доступ к базе старого сайта не добавлять. Новый контейнер копирует
   только перечисленные файлы; архивы и экземпляры баз исключены.
5. Проверить текущие корневые URL, вход, старый аккаунт и маршрут,
   `/numerology/`, расчёт на вымышленной дате, PDF и мобильную верстку.
   При отказе откатить предыдущий deployment и конфигурацию, не том.
6. При готовности включить опциональную привязку Telegram по переменным
   из development_portal/README.md и telegram_bot/README.md; проверить
   одноразовый вход и отзыв связи на реальном телефоне. Пока не включена,
   прежний бот/портал работают как раньше. Личные даты и расчёты не синхронизируются с Telegram. В новом кабинете
   пользователь отдельно подтверждает сохранение даты собственного расчёта.
   Сохраняется дата (не снимок PDF); отчёт можно пересчитать, скачать и
   удалить. Архив ограничен 50 датами на аккаунт; старые данные Neon
   не импортируются и не сопоставляются по дате или имени.
7. Не включать платежи и закрытую регистрацию без дополнительной проверки.
   Перед реальным запуском отдельно проверить и заменить устаревшие
   конфигурации доступа, проверить правовые документы и приватность.

Старый PR #65 перенесён сюда как изолированный калькулятор. Не вливать
его отдельно поверх этой ветки автоматически; после проверки сравнить
с учётом пересечений. PR #66 (Nexus) не входит в план восстановления.

## Фирменная молекулярная сцена

Исторический рисунок Витрувианского человека из `numerology_project/static/images/vitruvian.png`
сохранён. Архивные варианты `index_backup_2.html` и `templates/initiation.html` также сохранены.
После уточнения владельца числовой циферблат и вращающиеся крупные узлы убраны:
появились три тонкие пространственные электронные орбиты, крошечные световые
следы, связанные молекулярные фрагменты и сдержанные прохладные акценты на
чёрно-золотом фоне. Сам человек остаётся устойчивым центром композиции.
Это декоративная художественная интерпретация, не физическая модель атома,
персональный расчёт или оценка человека. Числа остаются в рабочих расчётах.

CSS без внешнего JS, WebGL, CDN и нового графического ассета. Движение можно
остановить; системный prefers-reduced-motion отключает анимации. Перед
выкладкой проверить SVG-маску, движение, паузу, мобильный и статический режимы.
Исторические разделы и источники остаются в Git; Лила, расширенные трактовки
и административное управление требуют отдельной проверки и подключения.

## Большой функциональный выпуск (портрет, пары, Лила, циклы, атлас)

В новой единой оболочке доступны следующие разделы, без перезаписи старых
архивов и формул:

- **/cabinet/reading — портрет.** Сохранены исходный расчёт полной даты
  (архив v8.2) и действующий модуль расчёта по дню рождения из бота. В
  сравнении показаны арифметические шаги и переданные в архив без изменений
  тексты. Редакционная версия бота может отличаться от старого текста
  портала; это явно указано. PDF прежней полной даты не выдаётся за PDF
  другого метода. Интерактивное поле с Витрувианским человеком раскрывает
  частоты всех девяти цифр, 4 рабочих числа и прежние варианты трактовок
  узлов, без произвольного назначения человеку уровня способностей.
- **/pair — пространство двоих.** Две отдельные карты, обе формулы и
  архивный аркан пары. Даты используются только для текущего результата,
  в базу и Telegram не передаются, не выдаются проценты совместимости или
  вердикты об отношениях. Вторую дату используют с согласия человека либо
  как вымышленный пример; диалоговые вопросы добровольны.
- **/lila — игра.** Историческая редакция пользователя, 72 клетки и 21
  переход из имеющейся базы, серверный кубик и история, отдельная
  приватная партия, записи обдумывания и явное удаление. Анимация броска,
  змей, лестниц и движения фишки; не азартная игра и не инструкция по
  принятию решений. Источник исторического контекста: British Library
  [Johnson 5,8](https://searcharchives.bl.uk/catalog/041-003286546).
  Противоречие архивного перехода 3→55 не исправлено выдуманным правилом,
  явно показано. Опасные конкретные советы старого архива не предлагаются
  к исполнению.
- **/cabinet/cycles — календарь.** Тот же модуль `cycle.py`, который
  использует Telegram, и неизменённая редакция годового цикла. Новые
  числовые периоды месяца/дня используют подтверждённую календарную
  арифметику с источником (без прогностических текстов): число месяца =
  свёртка числа года + месяца, число дня = свёртка числа месяца + дня.
  Реальные календарные даты, личные заметки с согласием и каскадным удалением.
  В Telegram — карточка дня только в ответ на запрос и обычная ссылка
  на кабинет; автоматических рассылок не включено.
- **/atlas, /atlas/numbers/1…9, /atlas/lo-shu, /atlas/arcana — музей.**
  Девять архивных цифровых архетипов, источники и отдельные варианты
  исходных соответствий; квадрат 3×3 с восьмью реальными равными суммами,
  поворот на 90°, музейные карточки с проверенными каталогами The Met.
  Ло Шу не подменяет психоматрицу и не используется для диагностики;
  исторические арканы отделены от позднейших трактовок.

Сайдбар и кабинет используют самостоятельные цвета направлений —
медь, бирюза, бордо, индиго — в единой тёмной системе. Сохранены
доступность клавиатуры и `prefers-reduced-motion`; движущиеся
композиции работают локально (CSS/SVG/JS). Повторно проверены формулы
и изоляция аккаунтов, без новых платных сервисов. Полноценная визуальная
приёмка реальным браузером и Android остаётся перед публикацией.

## Подробный PDF: редакция личности 2

В Neon владелец импортировал 9 русскоязычных записей (72 раздела) в
`public.numerologics_personality_v2`, по его подтверждению; прямой
удалённый SELECT из этого окружения ещё не выполнен. Старые таблицы
не заменяются. Включение отдельно и только после CI: в боте и на портале
`NUMEROLOGY_PERSONALITY_V2_ENABLED=1` и защищённая переменная
`NUMEROLOGY_EDITORIAL_DATABASE_URL` с выделенной ролью, получившей SELECT
на v2, без доступа к данным клиентов. Только число, RU и revision=2;
дата, ответы и аккаунт в Neon не передаются. Не копировать пароль в Git.
Сайт и бот используют единственный ReportLab renderer, 10 страниц A4,
8 полных разделов, нейтральный образ, частоты цифр, цикл и личный рабочий
лист. Запрос нескольких языков никогда не заменяется русским без согласия:
украинские и английские версии продолжают формировать прежний PDF.
Старый PDF на сайте оставлен; новые кнопки отдельно для дня и полной даты.
Отчёт по полной дате показывает частоты архива, не подменяет их формулой бота.
Короткий отчёт остаётся резервом в Telegram. Сохранён текущий способ выдачи,
Stars и локальные самоотчёты, без изменения цен. При отсутствии строки,
таймауте или ошибке разметки сайт показывает сообщение, не выдаёт старую
редакцию за новую. Проверить физическую загрузку и реальное чтение Neon
после включения; до этого новый функционал не объявлять работающим в проде.

## Лаборатория личности в кабинете

`/cabinet/personality-lab` — отдельная закрытая страница без автоматического
чтения клиентских данных. Восемь авторских субъективных оценок удовлетворённости
0–10: ясность, отдых, отношения, работа, ресурсы, обучение, повседневный
порядок, смысл. Не психометрическая шкала и не общий рейтинг. Одна отметка
на сферу и дату; пустые поля не затирают запись, ноль — явный ответ.
История 30/90 дней, последние/предыдущие **реальные** ответы и график с
пропущенными днями, без имитации оценок, анализ причин не автоматизируется.
Следующий шаг выбирается по теме самого человека; изменение последних
двух отметок даёт только нейтральный вопрос для самонаблюдения. Клиентский
график хранится на имеющемся SQLite-томе, отдельная owner-scoped таблица
`personality_checkin`. Сохранение с подтверждением, экспорт собственных
отметок CSV, удаление выбранной даты. Telegram, Neon, ИИ данные не получают.

По отдельному добровольному запросу пользователь выбирает одну из своих
сохранённых дат и один из двух методов. Только вычисленное число и язык
запрашиваются в Neon v2. Релевантная тема из редакционных восьми разделов
показывается **отдельно** от субъективной оценки. Не вычислять связь или
рекомендовать профессии, лечение, отношения или инвестиции по дате рождения.

Научный раздел — официальный переход к IPIP Big Five, O*NET Interest
Profiler и WHO-5. Местные тесты пока не имитируются: прежде нужны проверка
лицензии, эквивалентности RU/UK/EN, конкретной версии и ключей. Реестр будущих
методик: идентификатор, версия, издатель, исходная шкала и ключ ответа,
разрешённые языки, условия повторного применения, ограничения валидности,
согласие. Ответы научной анкеты должны храниться отдельно от числового
портрета, с самостоятельным журналом и правом удаления; никакой автосвязки
по архетипу. Возможное исследование связи — только с добровольным отдельным
согласием и заранее определённым протоколом, контрольной группой, независимой
выборкой и правом не участвовать. Не выдавать корреляцию за причинность.

По решению владельца атлас, Ло Шу и музей арканов пока отложены.
Код сохранён, маршруты/карточки отключены по умолчанию, тесты доступны
через явную тестовую настройку NUMEROLOGY_ATLAS_ENABLED. Ничего не удалено.

### Углублённая визуальная лаборатория

- Колесо восьми сфер строится по **одной выбранной дате**, не объединяет
  показатели разных дней. Контур только если есть все восемь ответов.
  Дополнительный пунктир сравнивает другой полный снимок; пропущенные
  значения не считаются нулём, частичные точки не замыкаются в полигон.
- Выбор двух собственных дат; таблица разниц только по совпадающим заполненным
  сферам, без суммарной оценки. 30-дневная тепловая карта показывает цифры
  каждого ответа и пустые клетки фактически отсутствующих наблюдений.
- Журнал добровольных экспериментов — выбранная сфера, дата и свой короткий
  шаг, статус «в планах / попробовал / пропустил» и наблюдение пользователя.
  До 100 записей, владелец может редактировать итог, выгружать отдельный CSV
  (ввод не превращается в формулу таблицы) и удалять запись с подтверждением.
  Не выводить причинную связь между экспериментом и самооценками; никаких
  автоматических напоминаний и внешних отправок. Дополнительная owner-scoped
  таблица на существующем томе, прежние записи не мигрируются и не стираются.

### Точка осмысления

Private cabinet journal at `/cabinet/reflection`. Drafts remain on the portal; users explicitly request one automated virtual consultant comment for each entry. No birth date, title, account ID, health scores or past entries go to the provider. No access via Telegram, Neon, search or operator interfaces. Religion is independently opt-in. No diagnoses or medical/financial/legal advice; urgent-risk response bypasses philosophical commentary. This is not a continuously monitored crisis channel. Sources are reviewed, enumerated, linked and labeled by type, never generated links. The underlying journal and user decisions remain separate from symbolic calculations. Users can edit drafts, cancel pending reviews, save decisions and delete entries; deletion cannot recall a request already sent or instantly erase backups.

The optional worker uses the same web service (one gunicorn worker), polls a durable SQLite queue, processes entries eligible from 07:00 Europe/Kyiv, and reserves a durable global daily attempt before each provider call. Default maximum 10 attempts/day, 2,600 output tokens/attempt; never automatically retries a failed request. Backlog can carry to subsequent days. Without explicit provider configuration the journal remains available, but requests to submit for review are rejected. No new Railway service.

Enable only after smoke testing with fictional data, owner approval of AI costs and provider/privacy review:
- `NUMEROLOGY_REFLECTION_WORKER=1`
- `NUMEROLOGY_REFLECTION_OPENAI_KEY` (dedicated, restricted project key; set via secrets, never commit)
- `NUMEROLOGY_REFLECTION_MODEL` (operator-selected Responses API model supporting strict JSON schema)
- Operator may set `NUMEROLOGY_REFLECTION_DAILY_LIMIT` (1–100, default 10; invalid limit disables worker); actual live cost depends on selected model/input/output. Provider `store:false` does not guarantee zero abuse-monitoring retention, see https://developers.openai.com/api/docs/guides/your-data.
- Admin readiness should expose only configuration availability, aggregate queue/error and attempt counts, never journal text. No new management endpoint is exposed in this release. Review consent, retention, backup and access policy before launch. Model safety and relevance need actual production-like evaluation; local provider tests do not validate generated advice.

Sources: WHO's stress self-help guide, Stanford Encyclopedia of Philosophy (Epictetus), Library of Congress (Lincoln's cabinet), and the Gospel of Luke 10 as optional religious literature, not proof. Only original editorial summaries are used. No reproduction of proprietary instruments.

### Независимый профиль, библиотека ситуаций и личная книга

- `/cabinet/profile`: 50-item IPIP representation of Goldberg (1992) lexical Big-Five markers. Source https://ipip.ori.org/New_IPIP-50-item-scale.htm; Russian item wording from Olga Hypponen's published translation https://ipip.ori.org/Russian50-itemBigFiveFactorMarkers.htm (obvious typos corrected); scoring https://ipip.ori.org/newScoringInstructions.htm. Each of five scales sums ten responses, positive 1–5 or reverse-keyed 6−response; min 10, max 50. No normative percentile, diagnostic thresholds, IQ, aptitude, or inference from birth. The RU product implementation has not been independently psychometrically validated; no cross-language change comparisons. Adults only. Save an explicit opt-in partial draft, finish all 50, persist only the five sums, delete individual results/drafts. Up to 20 completed records per account. Interests/values are separate original voluntary preferences (max 3 selected values, optional example). O*NET® Interest Profiler is an external official EN/ES link; its Developer License requires validation for modified tools, so no unofficial localized instrument. WHO-5 is an official external material; commercial use requires permission, so not reproduced. Existing eight subjective ratings and numerical reflections remain independent. No AI or Neon transmission.
- `/cabinet/situations`: eight original thematic editorial guides: relationships, conflicts, money, career, responsibility, uncertainty, stress, values. Reviewed source catalogue extended to eight sources including professional interests, financial education, historical education cooperation and ethics. Each item labels kind, analogy, questions and an optional reversible step. No religious content in automatic review without separate consent. No replication of licensed questionnaires. AI gets only approved source summaries and the consented situation, not profile values.
- `/cabinet/development-book`: on-demand ReportLab A4 codex; four opt-in sections and 30/90/365-day range (Kyiv dates; experiment uses planned day, decision uses updated date). Saved IPIP values, personal preferences, actual dated check-in points, chosen experiment notes and user's own closed decisions. No default selection; no raw IPIP responses, account identifiers, birth dates, source situations, titles or provider output. PDF stays in memory until download, owner-scoped SQL, no persisted export or third-party calls, no-store header. Each section has its own paginated chapter; empty sections explicitly say no data; chart has no interpolated points or normative score. Sample uses invented data. The web CI now installs pytest and runs the actual test functions instead of silently discovering only unittest classes.

### Атлас 188 жизненных ситуаций

The eight original topic guides remain. Each now contains 23 or 24 **original fictional scenarios** (188 total, distinct IDs/title/context/question/reversible step) with the value tension, a specific question, an optional safe next step and one reviewed reference. No copied cases or recommendations claimed to come directly from the reference. Martin Cohen's *101 Ethical Dilemmas* (Routledge) is a comparable published format, not a source of copied scenarios. Stanford Encyclopedia of Philosophy, Santa Clara Markkula Center, Harvard Program on Negotiation, OpenStax psychology and sociology, APA, WHO, CFPB, LOC and existing reviewed sources provide independent perspectives. The catalogue supports search by public keywords, topic and 12-card pagination, individual detail, optional prefill of topic and question in a new private journal draft; fictional content is not copied into the user's note or submitted automatically. No religious source is attached to a standard case. The virtual consultant's allowlist grows to 14 reviewed summaries; biblical story remains separately opt-in. Tests render all 188 details, check uniqueness, reference coverage and confirm opening the draft does not write or send anything.

### Три графические редакции личной книги

The book form accepts optional theme `folio` (default), `atlas`, or `modern`. Strict validation rejects unknown/duplicate choices. Folio uses parchment and engraved details; atlas uses light scientific panels; modern uses graphite, gold and a geometric helix. No change to consent, selected sections, data queries, or date bounds. All themes show the same underlying data: five-trait raw-score radar and previous comparable result (same language and version only), one-date wheel of life (missing axes explicitly absent), recent actual calendar cells (zero distinct from missing), eight dated scatter plots, experiment status counts and selected personal decision chronology, plus cover/contents. The demo reports carry visible synthetic-data marks on every page; they do not represent a real user. Output is generated in-memory. Real endpoint, empty data, long text, comparative scoring, rendering geometry and theme validation are tested.

### Карта личности — центральный экран кабинета

В `/cabinet` перед прежними разделами выводится единая карта
(`development_portal/personality_map.py`, `templates/personality_map.html`).
Все данные берутся из существующих таблиц текущего владельца:

- Последний день с отметками и предыдущий день: восемь осей, сравнение только
  измеренных значений; неполное колесо не заполняется.
- Отдельно восемь графиков фактических точек за 30 календарных дней (Киев),
  число дней и число наблюдений. Ноль — результат, отсутствие — пропуск.
- Последний результат IPIP (10–50) и разница с предыдущим результатом той же
  версии и языка; выбор ценностей и интересов. Это не общий индекс личности,
  процентили, диагноз или оценка способностей.
- Счётчики сохранённых экспериментов и состояний осмысления, без чтения личных
  текстов; ссылки на лабораторию, профиль, журнал, библиотеку и книгу PDF.
- Символический слой отдельно: только после явного выбора собственного
  сохранённого расчёта показываются оба существующих числа. Сохраняется только
  ссылка на расчёт в новой таблице `personality_map_selection` (FK cascade);
  снятие выбора не удаляет исходник. Числа никогда не влияют на графики.
  Переход к полной трактовке использует прежний экран расчёта.

Нет внешних запросов, нового платного сервиса, переноса базы или доступа
администраторов к содержанию карты. Записи не дублируются. Серверный Jinja,
адаптивные CSS/SVG без скриптов, пустые состояния, no-store, CSRF, проверка
владельца и удаления связанного расчёта. Оба метода арифметики сохранены.

### Маршрут изменений / ITER VITAE

`/cabinet/change-route` — действия на основе выбранных человеком целей,
а не автоматических выводов из числа рождения. До 40 личных целей с областью,
причиной, собственным признаком результата, необязательной датой и статусом.
Новая практика создаёт существующую запись `personality_experiment`, а связь
`change_goal_experiment` не дублирует данные. Можно прикрепить свой прежний
эксперимент той же сферы, менять наблюдение с обоих экранов, снять связь;
удаление цели не удаляет журнал. Изменение сферы связанной цели запрещено,
чтобы не переписывать историю. Пауза/завершение не уничтожает действия.

Месячный обзор показывает фактические первые/последние оценки каждой сферы
и текущие статусы действий по датам планирования. Пропуск не равен нулю,
разница не доказывает причины. Пользователь формулирует три собственных
вывода, может изменить/удалить их без затрагивания исходных записей, выгрузить
CSV с защитой от формул. В книге появилась отдельная, не выбранная по
умолчанию глава «Мои цели и месячные обзоры» (личные тексты, изменённые за
выбранный период, не копии действий). Генератор остаётся общим для трёх тем.
Карта личности показывает число активных целей, планируемых связанных
действий и первую плановую дату без текста. SQLite, владелец записи, CSRF,
no-store, без новых внешних запросов и расходов. Все таблицы добавляются
без разрушения прежних данных; отдельные тесты проверяют изоляцию и удаление.

## Единая редакционная база и психоматрица
Портрет по дню рождения, 8 глав, три жизненных ситуации и девять ячеек
с четырьмя вариантами по повторениям (0/1/2/3+) теперь читаются из
версионированной редакционной БД. Веб-портрет и лаборатория используют
один каталог, PDF дополнен двумя страницами (12 страниц). Ни одна ячейка
не является измерением личности, интеллекта или состояния здоровья.
Neon: новая изолированная таблица `public.numerology_knowledge_v1`
(number, locale, revision, content JSONB), только SELECT из приложения.
Для наполнения владелец может сгенерировать SQL:
`python scripts/export_numerology_knowledge_sql.py > knowledge.sql`.
Выполнить его в редакторе нужной Neon БД, отдельно выдать SELECT уже
существующей выделенной роли портала; не выдавать доступ PUBLIC.
SQL добавляет только отсутствующие записи, не меняет v2 и данные клиентов.
Пока Neon-публикация недоступна, полной редакцией управляет отдельная
SQLite БД рядом с порталом на томе (`numerology-knowledge-v1.sqlite3`);
автоматическое заполнение только отсутствующих 9 строк, правки сохраняются
между перезапусками. Из прежней Neon v2 читается утверждённая базовая часть,
если доступна. HTML показывает фактические источники; дата и данные
пользователя в Neon не передаются. Бот пока использует предыдущую редакцию.

## Редакция сайта, кабинет и управление (27.12)
- Публичная энциклопедия `/learn`, девять отдельных карточек, интерактивная матрица, 188 вымышленных ситуаций, 72 практики, источник/границы метода. Только публичные материалы и опубликованный журнал `/articles` попадают в sitemap. Приватный кабинет, админка, результаты расчётов и поисковые запросы не индексируются.
- `/cabinet/focus`: личный выбор сферы, добровольный выбор по последней фактической самооценке, действие и вопрос, вечерняя отметка, недельное сравнение наблюдений. Дата Europe/Kyiv; ничего не отправляется автоматически.
- `/admin`: отдельные роли владельца, редактора и поддержки; существующие персональные записи не выдаются в панели. Приостановка блокирует новые входы и существующий сеанс, восстановление обратимо. Редактор готовит черновик и явно публикует. Публикации не замещают исходные трактовки в Neon. Расширения/матрица редактируются в `/admin/knowledge`, с историей локальной публикации и восстановлением только в черновик.
- Владелец **не назначается автоматически**. После проверки существующего аккаунта задаётся либо `NUMEROLOGY_ADMIN_OWNER_ID` (точный ID уже существующей учётной записи), либо `NUMEROLOGY_ADMIN_OWNER_LOGIN` и отдельный сильный `NUMEROLOGY_ADMIN_OWNER_SECRET` (32–128 безопасных символов; не пароль клиента, не пригласительный код). Во втором случае владелец входит в свой кабинет и подтверждает секрет на `/admin`. Отсутствие настройки закрывает административный доступ без влияния на клиентский.
- OmniFactory: отдельный ключ чтения `NUMEROLOGY_ADMIN_API_TOKEN`, отдельный ключ записи только флагов `NUMEROLOGY_ADMIN_WRITE_TOKEN`. Передавать только как Bearer в серверных запросах. GET `/api/ops/v1/status` возвращает агрегаты и текущие флаги, ревизию; POST `/api/ops/v1/features` принимает только `{revision, flags}`, где flags — непустой набор разрешённых логических переключателей. Устаревшая ревизия — 409, повторно перечитать; нет автоматического повтора записи. Ни один ключ не даёт доступ к личным текстам, датам рождения, паролям, выставлению ролей или SQL. Без явной конфигурации токенов доступ закрыт.
- Переключатели не удаляют пользовательские записи. Личный архив старых маршрутов сохраняется только для просмотра. Публичный быстрый расчёт продолжает работать отдельно от полного личного отчёта.

## Фирменная редакция Numerology
Единая визуальная подпись на всех страницах, включая вход, кабинет, архив, публичный калькулятор и административную студию. Графит, латунные линии, спокойные изумрудные акценты и сохранённые орбитальные анимации; читаемые шрифты с кириллицей Cormorant Garamond и Inter размещены локально (лицензии SIL OFL в static/brand-fonts). Нет внешних шрифтов, новых трекеров, изменения формул, авторизации или клиентских таблиц. Общий подвал включает ссылки на основные разделы, OmniFactory, Founder & Creator Yevhenii Bondariev и Inspired by Olga Voloshka. Архивный standalone-калькулятор Genesis сохраняет свой прежний интерфейс.

### Единый поиск и личная библиотека (редакционный выпуск)
- `/learn/search`: единый поиск по открытым 9 образам, 72 практикам, 188 вымышленным ситуациям и опубликованному журналу; фильтры по разделам, локальная сортировка по релевантности и пагинация. Поисковые строки не сохраняются приложением; только публичный каталог, без подбора по дате рождения. Нет индексации результатов поиска.
- `/cabinet/library`: личная коллекция на существующей SQLite-базе; 400 ссылок на канонические идентификаторы, отметки «к чтению/практике» и «прочитано/попробовано», обратимая отметка и удаление. Нет автоматической регистрации просмотров, оценивания поведения или передачи записей в OmniFactory. Сохранено лишь то, что пользователь сам добавил.
- Интеграция с опубликованной базой: при снятии статьи с публикации или выключении публичной библиотеки содержание скрывается; владелец коллекции всё ещё может убрать свою отметку. `public_library` управляется существующим переключателем в студии; нет новой лицензии, внешнего API и новых секретов.
- Все заголовки используют семейство и насыщенность фирменной надписи NUMEROLOGY. Межбуквенные интервалы и масштабы адаптированы к длинным кириллическим заголовкам; основной текст сохраняет интерфейсный шрифт. Стиль старого отдельного калькулятора не меняется вне смонтированного NumerologyPortal.

### Почта и отчёты (Modern)

В личном кабинете /cabinet/email доступна привязка одного адреса через
одноразовый код (10 минут, пять попыток). Передача PDF (портрет или книга)
требует отдельного явного согласия на конкретную отправку. PDF отправляется
только на подтверждённый текущий адрес. Короткий публичный расчёт не отправляет
почту; скачивание остаётся доступно. История за 30 дней хранит состояние
запроса, не сам документ и не код. Принятие почтовым сервисом не означает
доставку в ящик; автоматического повторения нет. Лимиты 4 запроса в час,
8 за сутки на аккаунт и адрес, 80 за сутки на портал, пауза 60 секунд.
Не используется SMTP, поскольку Railway Hobby/Trial блокирует его.

Настройки сервиса NumerologyPortal: `NUMEROLOGY_EMAIL_ENABLED=1`
(по умолчанию выключено), `NUMEROLOGY_EMAIL_FROM` (подтверждённый отправитель
Brevo), `NUMEROLOGY_BREVO_API_KEY` (ключ через Railway Secrets, не в коде или чате).
Подключение исключительно к официальному HTTPS API Brevo. Платный тариф не нужен
при пределах бесплатного плана; не включать платное автоматическое превышение.
У отправителя должен быть подтверждённый адрес, для стабильной доставляемости
предпочтителен собственный аутентифицированный домен. Не считать тест с подменённым
транспортом подтверждением живой доставки. Владелец может приостановить почту в
/admin. Существующие 13 флагов OmniFactory не изменяются; отдельное подключение
управления почтой из Omni будет согласовано при активации связки.

### Личный цикл самопознания (27.12)
- `/cabinet/self-discovery`: главная точка возвращения, ссылка из личного кабинета и из блока практических ориентиров портрета. Портрет по дню рождения остаётся символическим, не измерением психики.
- Сохранённые вручную дневниковые отметки (чувство, тема и два необязательных текста) по одной записи за дату, возможность исправить или удалить. Тексты не передаются в ИИ/аналитику/OmniFactory.
- Девять редактируемых идей практики, по явному выбору темы или выбранному портрету. Действия хранятся в существующем `personality_experiment`, повторное подтверждение того же шага на ту же дату не создаёт дубликат. Обзор недели с отметкой результата и переходы к фокусу дня, точке осмысления, целям.
- Календарный обзор со счётчиками и графиками частоты собственных отметок; сравнение первой и последней оценки в восьми сферах только при наличии данных. Выбранный календарный месяц передаётся в существующую книгу развития (Modern по умолчанию); раздел дневника содержит только агрегаты, без исходных текстов.
- Управляется существующим флагом `personality` через OmniFactory, ссылки на смежные разделы учитывают их собственные флаги. Миграция аддитивная, существующие расчёты, аккаунты и данные не изменяются. Нет новых внешних API, уведомлений, подписок или фоновых расходов.

### Продажи полного цифрового портрета / WayForPay
- `/admin/commerce`: один продукт — полный PDF Modern (12 страниц), цена UAH, режимы бесплатного пилота, теста, платной выдачи и паузы; VIP по ID существующего аккаунта и аудит. При первом запуске цена не назначена, **пилот сохраняется бесплатным**, все старые данные остаются.
- `/cabinet/reading`: онлайн-трактовка и короткий публичный PDF не блокируются. Полный PDF и его e-mail выдаются только в пилоте, по активному VIP или после подтверждённой оплаты **этой даты**. Личный `/cabinet/orders` содержит заказы и повторное скачивание; цена неизменна для созданного счёта. Сохранённая дата изолирована от финансового журнала и не передаётся провайдеру.
- Hosted Checkout WayForPay (тот же протокол, что Food_Porn); форма подписана HMAC-MD5 по контракту провайдера, POST callback проверяет подпись, merchant, order reference, сумму/валюту, Approved + reason 1100; entitlement создаётся атомарно и идемпотентно. Return URL только возвращает в кабинет, не выдаёт право. CHECK_STATUS выполняется по кнопке с ограничением частоты, подписанный ответ обязателен. Тестовые платежи не дают платного права, подписанный Refunded/Voided отзывает право по соответствующему заказу, повторная оплата видна для ручной сверки. Частичные возвраты, комиссия, фискализация и банковская сверка — отдельно, не автоматизируются.
- API OmniFactory: GET/POST `/api/ops/v1/commerce`, прежние отдельные read/write токены; ответ только с агрегатами, CAS revision и explicit confirm для записи. Контракт `/status` не изменён. Telegram Stars использует отдельный действующий контур, web UAH не смешивается с XTR.
- Railway variables NumerologyPortal: NUMEROLOGY_WFP_MODE=sandbox или live; NUMEROLOGY_WFP_ACCOUNT, NUMEROLOGY_WFP_SECRET, NUMEROLOGY_WFP_DOMAIN (одобренный в WayForPay домен), NUMEROLOGY_WFP_TERMS и NUMEROLOGY_WFP_SUPPORT (HTTPS). Для sandbox допускается только документированный test_merch_n1, право на платный PDF отсутствует. Реальная выдача требует NUMEROLOGY_WFP_LIVE_ENABLED=1, действующих реквизитов, опубликованных условий/поддержки и ручного перехода в paid владельцем. Не копировать автоматически merchant secret Food_Porn, не включать до подтверждения мерчанта, реквизитов оператора, условий продажи/возврата и теста. Ключи только в защищённых variables, не в чате.
- Документация провайдера: https://wiki.wayforpay.com/en/view/852102 и https://wiki.wayforpay.com/en/view/852117. Проверки в изолированной БД и синтетический подписанный ответ; не совершались внешние реальные платежи.
