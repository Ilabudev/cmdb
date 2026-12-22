# Функциональные требования — актуальный снимок

Источник: docs/requirements.md, синхронизация 2026-12-20.

## FR-1
- source: docs/requirements.md §5.
- description: CRUD CI через UI и API; атрибуты валидируются по схеме типа (ошибки — по полям); изменение требует прав по разделу 3.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-2
- source: docs/requirements.md §5.
- description: Список CI: фильтры по типу, статусу, ИС, тегам и значениям атрибутов. Между полями — И, внутри одного поля — ИЛИ. Одно поле поиска с выбором режима: частичное совпадение имени/описания либо точное совпадение DNS-имени, IP или ключа ITSM; фильтры дополнительно ограничивают поиск. Для текста доступны равно/содержит, для числа и даты — точное значение/диапазон, для перечислений — одно/несколько значений, для любого поля — Задано/Не задано. Сортировка по имени, типу, статусу, времени изменения; по умолчанию имя А → Я. Страница по умолчанию 50 записей, выбор 25/50/100; смена поиска, фильтра или сортировки возвращает первую страницу.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-3
- source: docs/requirements.md §5.
- description: Карточка CI: поля, атрибуты, ИС, входящие/исходящие связи (для `network_flow` — список правил), история.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-4
- source: docs/requirements.md §5.
- description: Мягкое удаление с восстановлением; удаление CI мягко удаляет его связи, ручное удаление связи тоже мягкое. При восстановлении рассматриваются все удалённые связи CI, включая ранее удалённые вручную. Связи с удалённым вторым концом, недопустимые по текущей схеме/парам типов или дублирующие новую связь остаются удалёнными; причины пропуска показываются, восстановление CI не блокируется. При дубле восстанавливается новая допустимая связь, старая остаётся удалённой. Восстановление второго CI повторно рассматривает связь с обычными проверками. Сам CI должен соответствовать текущей схеме: поля исправляются при восстановлении и сохраняются вместе с ним после успешной проверки. Имя удалённого CI можно использовать повторно; конфликт имени с живым CI блокирует восстановление. Права автоматического восстановления связей определяются по восстанавливаемому CI (FR-19).
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-5
- source: docs/requirements.md §5.
- description: Админ управляет типами CI и их схемой атрибутов через UI (редактор полей, без ручного JSON) и API.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-6
- source: docs/requirements.md §5.
- description: Изменение схемы CI или связей проверяется на существующих данных до применения и повторно при применении по актуальным данным. Результат — сообщение об успехе либо отчёт с записями, полями и причинами несовместимости. Новые поля остаются без значения, автоматического заполнения нет; интерфейс показывает «Не задано». Несовместимость, включая отсутствие нового обязательного поля, блокирует применение; прежняя схема и данные сохраняются. Удаление заполненного поля допускается после явного подтверждения с числом затронутых CI: поле и значения удаляются, изменения пишутся в аудит. Работа сотрудников на время предпросмотра не блокируется.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-7
- source: docs/requirements.md §5.
- description: Админ управляет типами связей, допустимыми парами и схемой атрибутов связи.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-8
- source: docs/requirements.md §5.
- description: Создание/удаление связей из карточки CI с проверкой допустимых пар; цель — любой существующий CI, права определяются по источнику.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-9
- source: docs/requirements.md §5.
- description: Граф окружения CI: глубина 1–5, направление (зависимости / зависимые / оба), фильтр по типам связей и CI.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-10
- source: docs/requirements.md §5.
- description: Анализ влияния: список всех CI, транзитивно зависящих от выбранного (по связям с `propagates_impact`, включая сетевые взаимодействия), с путём до каждого; выведенные из эксплуатации скрыты, есть флажок «показать выведенные»; экспорт результата.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-11
- source: docs/requirements.md §5.
- description: Интерактивная визуализация графа в UI (масштаб, раскрытие узлов, переход в карточку).
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-12
- source: docs/requirements.md §5.
- description: Импорт ВМ из CSV/XLSX: ИС задаётся параметром (должна существовать, пользователь — в её перечне), столбцы `dns_name`, `ip` (обязательны), `cpu`, `ram_gb`, `disk_gb`, `os`, `environment`, `itsm_key`; ключ сопоставления — DNS-имя; режимы «только создать» / «создать или обновить».
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-13
- source: docs/requirements.md §5.
- description: Пробный прогон (dry-run) включён по умолчанию: отчёт «создано / обновлено / без изменений / пропущено (ошибка или предупреждение) по строкам» и список участников ИС, которых нет в файле; применение построчно (подтранзакция на строку, общий `import_id`), отката нет. Перед применением обязателен успешный dry-run для применяемого файла. Пустая ячейка не меняет поле, `<null>` очищает.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-14
- source: docs/requirements.md §5.
- description: Импорт сетевых взаимодействий: ИС — параметр, столбцы `source`, `target`, `protocol`, `port`, `description` присутствуют в шаблоне; значения обязательны, кроме `port` для `icmp`/`any`: для них ячейка `port` пуста, для `tcp`/`udp` порт обязателен. Источник и цель — DNS-имена; источник обязан входить в ИС; строки одной пары сливаются в `rules[]`; режим один — добавить и обновить (ничего не удаляет).
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-15
- source: docs/requirements.md §5.
- description: Экспорт текущей выборки списка CI, перечня сетевых взаимодействий ИС и результата анализа влияния в CSV/XLSX; скачивание шаблона файла для каждого вида импорта.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-16
- source: docs/requirements.md §5.
- description: Каждое фактическое изменение CI, связи, типа, шаблона и перечня УЗ пишется в аудит с diff, автором, источником и import_id. Применение шаблона записывает каждое изменение и одно итоговое событие в той же транзакции. Сохранение без фактических изменений не создаёт событие аудита и не меняет updated_at.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-17
- source: docs/requirements.md §5.
- description: Просмотр истории по CI и общая лента с фильтрами (автор, период, сущность) доступны всем ролям.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-18
- source: docs/requirements.md §5.
- description: Вход через OIDC (Authorization Code + PKCE), API принимает Bearer JWT.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-19
- source: docs/requirements.md §5.
- description: Проверка роли на каждом эндпоинте (require(Role.X)) и перечня УЗ ИС на каждой записи; admin правит всё. Обычные операции со связью проверяются по ИС источника. Исключение: автоматическое восстановление связей вместе с CI, включая входящие из другой ИС, проверяется по восстанавливаемому CI; дополнительных прав на ИС источника не требует. Проверки живого второго конца, допустимости и дублей сохраняются.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-20
- source: docs/requirements.md §5.
- description: Тип `information_system`, атрибуты по 4.4; создание, изменение и удаление ИС — admin.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-21
- source: docs/requirements.md §5.
- description: Каждый CI создаётся внутри ИС и входит ровно в одну; удаление ИС с живыми CI запрещено; переноса между ИС нет.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-22
- source: docs/requirements.md §5.
- description: Перечень УЗ ИС: добавление/удаление УЗ (admin), запись в аудит; сервисные клиенты включаются так же.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-23
- source: docs/requirements.md §5.
- description: Атрибуты связей (`relations.attributes`) и схема типа связи (`attribute_schema`), общий механизм валидации с CI.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-24
- source: docs/requirements.md §5.
- description: Тип `network_flow` и список правил `rules[]` по 4.5; `source` у каждого правила.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-25
- source: docs/requirements.md §5.
- description: Шаблоны по 4.6: версии, применение по явному списку, обновление до версии, снятие применения, `deprecated`, запрет удаления при ссылках.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-26
- source: docs/requirements.md §5.
- description: `GET /api/v1/cis/{id}/information-systems`: `member_of` (ИС ВМ) и `consumes` (ИС, к ВМ которых она обращается по `network_flow`, один переход, с `via`), контур (`environment`) CI.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-27
- source: docs/requirements.md §5.
- description: Пакетный запрос `POST /api/v1/cis/information-systems:batch` до 500 позиций (DNS-имя / IP / ключ ITSM), результат по каждой позиции: найдено / `not_found` / `ambiguous`.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-28
- source: docs/requirements.md §5.
- description: Перечень сетевых взаимодействий ИС (`direction=outgoing|incoming`): по строке на правило, признак `internal` (цель в той же ИС) и фильтр «только внешние»; выборка одним запросом.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-29
- source: docs/requirements.md §5.
- description: Ключ ITSM: необязательное уникальное поле CI, поиск по нему в API и UI.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-30
- source: docs/requirements.md §5.
- description: Предупреждение со списком зависимых при выводе из эксплуатации и удалении CI; подтверждение.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-31
- source: docs/requirements.md §5.
- description: Создание дочернего CI из карточки с предзаполненной связью («+ ВМ на этом хосте»).
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-32
- source: docs/requirements.md §5.8; обсуждение E2.
- description: Администратор задаёт ключевые атрибуты каждого типа связи. Дубль обычной связи среди живых записей определяется по типу, source, target и значениям выбранных ключевых атрибутов; неключевые атрибуты не участвуют. Все выбранные ключевые атрибуты обязательны; пустой набор означает уникальность только по типу/source/target. Для network_flow сохраняется одна связь на направленную пару ВМ, ключ правил первоначально protocol/port; для icmp/any порт отсутствует и это разрешённое исключение. Ограничение member_of «одна ИС у CI» сохраняется. Перед изменением ключа проверяются все живые связи типа: дубли показываются в отчёте и блокируют изменение, конфликты устраняются вручную, без автоматического объединения или удаления. Правило дублей применяется при восстановлении.
- acceptance: Настройка admin; проверка обычных связей по ключу; сохранение ограничений network_flow и member_of; применение проверки при восстановлении.
- scope: типы связей, уникальность, восстановление.

## Приёмка С1–С13

Сценарии и альтернативы целиком сохранены в docs/scenarios.md; они не объявляются пройденными на основании статуса модели БД.

С13 «Поиск ИС и изучение её состава» утверждён в CMDB-23. Базовый проход P1; переход к сетевым взаимодействиям после P2.
Связь каждого FR/NFR с фазами P1–P6 и фичами указана в [REQUIREMENTS.md](../REQUIREMENTS.md).
Критерии отдельных историй хранятся согласно [docs/user-stories.md](../../docs/user-stories.md).
