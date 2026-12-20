# Функциональные требования — актуальный снимок

Источник: docs/requirements.md, синхронизация 2026-12-20.

## FR-1
- source: docs/requirements.md §5.
- description: CRUD CI через UI и API; атрибуты валидируются по схеме типа (ошибки — по полям); изменение требует прав по разделу 3.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-2
- source: docs/requirements.md §5.
- description: Список CI: фильтр по типу, статусу, ИС, тегам, значениям атрибутов; поиск по имени/описанию; точный поиск по DNS-имени, IP и ключу ITSM; сортировка; пагинация.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-3
- source: docs/requirements.md §5.
- description: Карточка CI: поля, атрибуты, ИС, входящие/исходящие связи (для `network_flow` — список правил), история.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-4
- source: docs/requirements.md §5.
- description: Мягкое удаление с возможностью восстановления; при удалении CI его связи также помечаются удалёнными. Имя удалённого CI можно использовать повторно; восстановление при конфликте имён — ошибка.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-5
- source: docs/requirements.md §5.
- description: Админ управляет типами CI и их схемой атрибутов через UI (редактор полей, без ручного JSON) и API.
- acceptance: docs/scenarios.md; общий критерий docs/plan.md §3.
- scope: MVP.

## FR-6
- source: docs/requirements.md §5.
- description: Изменение схемы (CI и связей) не ломает существующие данные: новые обязательные поля требуют значения по умолчанию; несоответствующие записи показываются в отчёте.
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
- description: Каждое изменение CI, связи, типа, шаблона и перечня УЗ пишется в аудит с diff, автором, источником и `import_id`. При применении шаблона записываются события каждого изменения и одно итоговое событие применения (`source=template`) в той же транзакции, что и изменения.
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
- description: Проверка ролей на каждом эндпоинте (`require(Role.X)`) и проверка перечня УЗ ИС на каждой записи.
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

## Приёмка С1–С12

Сценарии и альтернативы целиком сохранены в docs/scenarios.md; они не объявляются пройденными на основании статуса модели БД.
