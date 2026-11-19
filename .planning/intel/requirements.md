# Требования и критерии приёмки CMDB

Источник требований: docs/requirements.md v0.2, разделы 5–6. Номера FR/NFR
сохраняются. Смешанная классификация SPEC не исключает продуктовые требования.
Все записи ниже описывают целевое поведение, а не подтверждённую реализацию.
Полный текст и ограничения берутся из источников; краткие записи не заменяют их.

## FR-1
- source: docs/requirements.md §5.1; docs/scenarios.md С2, С7, С12.
- description: CRUD CI через UI/API с валидацией атрибутов и правами по ИС.
- acceptance: Ошибки атрибутов привязаны к полям; запись доступна по правилам раздела 3 требований.
- scope: CI.

## FR-2
- source: docs/requirements.md §5.1; docs/scenarios.md С3, С9.
- description: Фильтры списка по типу, статусу, ИС, тегам и атрибутам, поиск по имени/описанию, точный поиск по DNS/IP/ITSM, сортировка и пагинация.
- acceptance: Каждый перечисленный способ поиска и отбора поддерживается.
- scope: список CI.

## FR-3
- source: docs/requirements.md §5.1.
- description: Карточка CI с полями, атрибутами, ИС, входящими/исходящими связями, сетевыми правилами и историей.
- acceptance: Все перечисленные сведения доступны в карточке.
- scope: карточка CI.

## FR-4
- source: docs/requirements.md §5.1; docs/scenarios.md С5, Р4.
- description: Мягкое удаление и восстановление CI; удаление его связей, повторное использование имени.
- acceptance: Связи помечаются удалёнными вместе с CI; восстановление при конфликте имени отклоняется.
- scope: жизненный цикл CI.

## FR-5
- source: docs/requirements.md §5.2; docs/scenarios.md С7.
- description: Admin управляет типами CI и схемами через UI/API.
- acceptance: Редактор полей не требует ручного JSON; новый тип позволяет сразу создавать CI.
- scope: типы CI.

## FR-6
- source: docs/requirements.md §5.2; docs/scenarios.md С7.
- description: Изменения схем CI и связей сохраняют совместимость данных.
- acceptance: Для новых обязательных полей требуется default; несовместимые записи выводятся в отчёте.
- scope: JSON Schema.

## FR-7
- source: docs/requirements.md §5.2; docs/scenarios.md С7.
- description: Admin управляет типами связей, допустимыми парами и схемами атрибутов.
- acceptance: Пары и схема редактируются; встроенные типы не удаляются.
- scope: типы связей.

## FR-8
- source: docs/requirements.md §5.3; docs/scenarios.md С2.
- description: Создание и удаление связей из карточки с проверкой допустимых пар.
- acceptance: Цель — любой допустимый живой CI; права проверяются по источнику; дубль даёт 409.
- scope: связи.

## FR-9
- source: docs/requirements.md §5.3; docs/scenarios.md С2–С4.
- description: Граф окружения глубиной 1–5 с выбором направления и фильтрами типов CI/связей.
- acceptance: Направления зависимости, зависимые и оба соответствуют source → target = зависит от.
- scope: граф.

## FR-10
- source: docs/requirements.md §5.3; docs/scenarios.md С3.
- description: Все транзитивно зависимые CI по propagates_impact, включая network_flow, с путями и экспортом.
- acceptance: Обход против стрелок; циклы не дублируют CI, минимальная глубина; decommissioned скрыты по умолчанию и доступны по флажку.
- scope: анализ влияния.

## FR-11
- source: docs/requirements.md §5.3; docs/scenarios.md С4.
- description: Интерактивная визуализация графа.
- acceptance: Масштаб, раскрытие узлов и переход к карточке.
- scope: UI графа.

## FR-12
- source: docs/requirements.md §5.4; docs/scenarios.md С1, С6.
- description: Импорт ВМ CSV/XLSX в одну существующую ИС; DNS-имя — ключ; режимы создать либо создать/обновить.
- acceptance: dns_name/ip обязательны; опциональные cpu, ram_gb, disk_gb, os, environment, itsm_key; нужны права выбранной ИС.
- scope: импорт ВМ.

## FR-13
- source: docs/requirements.md §5.4; docs/scenarios.md С1, С6.
- description: Dry-run по умолчанию, построчное применение, отчёт и общий import_id, без отката всего файла.
- acceptance: Создано/обновлено/без изменений/пропущено с причинами; отсутствующие участники ИС показаны; пустая ячейка не меняет, <null> очищает; неизменённые строки не пишут аудит. Перед применением обязателен успешный предварительный dry-run (согласовано W4); механизм проверки актуальности файла/результата определяется в E6.1.
- scope: общий импорт.

## FR-14
- source: docs/requirements.md §5.4; docs/scenarios.md С1.
- description: Импорт сетевых взаимодействий по DNS-именам источника и цели, слияние строк пары в rules[].
- acceptance: Источник входит в ИС файла; режим добавляет/обновляет, не удаляет; source/target/protocol/description обязательны. Столбец port присутствует; значение обязательно для tcp/udp и пусто для icmp/any (согласовано W1).
- scope: импорт network_flow.

## FR-15
- source: docs/requirements.md §5.4; docs/scenarios.md С1, С3, С10.
- description: Экспорт списка CI, правил ИС и анализа влияния в CSV/XLSX; шаблоны импортных файлов.
- acceptance: Экспорт соответствует текущей выборке; доступны оба шаблона импорта.
- scope: экспорт.

## FR-16
- source: docs/requirements.md §5.5; docs/scenarios.md С1, С6, С8, С11, С12.
- description: Аудит каждого изменения CI, связи, типа, шаблона и перечня УЗ с diff, автором, источником, import_id.
- acceptance: Аудит атомарен с изменением; история бессрочна. Применение шаблона записывает события каждого изменения и одно итоговое событие операции в той же транзакции (согласовано W2).
- scope: аудит.

## FR-17
- source: docs/requirements.md §5.5; docs/scenarios.md С8.
- description: История CI и общая лента доступны всем ролям.
- acceptance: Фильтры по автору, периоду и сущности; видны diff, источник и import_id.
- scope: история.

## FR-18
- source: docs/requirements.md §5.6.
- description: OIDC Authorization Code + PKCE и Bearer JWT для API.
- acceptance: Вход использует указанный поток; API принимает и проверяет токен.
- scope: аутентификация.

## FR-19
- source: docs/requirements.md §3, §5.6.
- description: require(Role.X) на эндпоинтах и проверка перечня УЗ ИС на каждой записи.
- acceptance: viewer < editor < admin; editor пишет только в разрешённых ИС, admin — в любых; права связи по источнику.
- scope: авторизация.

## FR-20
- source: docs/requirements.md §4.4, §5.7; docs/scenarios.md С12.
- description: information_system с атрибутами по §4.4; CRUD ИС выполняет admin.
- acceptance: code уникален среди живых ИС; обязательны code, kind и criticality.
- scope: ИС.

## FR-21
- source: docs/requirements.md §4.4, §5.7; docs/scenarios.md С2, С12.
- description: Каждый CI, кроме ИС, создаётся внутри ровно одной ИС; перенос запрещён.
- acceptance: ИС с живыми CI не удаляется; принадлежность обязательна и единственна.
- scope: member_of.

## FR-22
- source: docs/requirements.md §5.7; docs/scenarios.md С12.
- description: Admin ведёт перечень УЗ ИС; изменения аудируются.
- acceptance: preferred_username применяется одинаково к людям и сервисным клиентам.
- scope: is_editors.

## FR-23
- source: docs/requirements.md §5.7.
- description: JSONB-атрибуты связей и attribute_schema типа с общей валидацией CI/связей.
- acceptance: Атрибуты соответствуют JSON Schema 2020-12.
- scope: атрибуты связей.

## FR-24
- source: docs/requirements.md §4.5, §5.7.
- description: network_flow vm → vm, одна связь на упорядоченную пару, rules[] и источник каждого правила.
- acceptance: Непустые rules[], уникальный (protocol, port), обязательное описание; tcp/udp требуют порт 1–65535 или диапазон, icmp/any запрещают порт.
- scope: сетевые правила.

## FR-25
- source: docs/requirements.md §4.6, §5.7; docs/scenarios.md С11.
- description: Шаблон с одной целью, неизменяемыми версиями, явным применением, обновлением, снятием и deprecated.
- acceptance: До 500 ВМ с предпросмотром; права по каждой ВМ, существующие правила пропускаются, ссылки на шаблон в правилах; удаление при ссылках запрещено.
- scope: шаблоны.

## FR-26
- source: docs/requirements.md §5.7; docs/scenarios.md С9.
- description: GET /api/v1/cis/{id}/information-systems возвращает member_of, consumes с via и environment.
- acceptance: consumes вычисляется по network_flow за один переход; 404 при отсутствии CI.
- scope: API ИС по CI.

## FR-27
- source: docs/requirements.md §5.7; docs/scenarios.md С9.
- description: POST /api/v1/cis/information-systems:batch до 500 DNS/IP/ITSM-позиций.
- acceptance: По каждой позиции найдено, not_found или ambiguous; частичный успех допустим.
- scope: пакетный API.

## FR-28
- source: docs/requirements.md §5.7; docs/scenarios.md С10.
- description: GET /api/v1/cis/{id}/network-rules с direction=outgoing|incoming.
- acceptance: Одна строка на правило; internal и фильтр внешних; один SQL-запрос, пагинация, удалённые исключены; decommissioned скрыты по умолчанию.
- scope: правила ИС.

## FR-29
- source: docs/requirements.md §5.7; docs/scenarios.md С9.
- description: Необязательный уникальный среди живых CI ключ ITSM.
- acceptance: Поиск в UI/API; в сопоставлении импорта не участвует.
- scope: itsm_key.

## FR-30
- source: docs/requirements.md §5.7; docs/scenarios.md С5, Р6.
- description: При выводе из эксплуатации и удалении — предупреждение со списком зависимых и подтверждением.
- acceptance: Пользователь может отменить или подтвердить; это не запрет операции.
- scope: влияние изменения состояния.

## FR-31
- source: docs/requirements.md §5.7; docs/scenarios.md С2, Р2.
- description: Создание дочернего CI из карточки с предзаполненной связью.
- acceptance: При создании ВМ из гипервизора выбирается доступная ИС, runs_on выставляется сразу.
- scope: создание CI.

## Приёмка С1–С12

- source: docs/scenarios.md.
- description: С1 — первичный импорт; С2 — сервер и ВМ; С3 — влияние; С4 — диагностика; С5 — вывод; С6 — повторный импорт; С7 — типы; С8 — история; С9 — ИС по CI; С10 — правила ИС; С11 — шаблоны; С12 — ИС и УЗ.
- acceptance: Полные шаги, предусловия и альтернативы каждого сценария сохраняются в исходнике; наличие smoke e2e не подтверждает выполнение этих сценариев.
- scope: приёмка MVP.
