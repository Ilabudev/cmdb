# Технические ограничения

## NFR-1
- source: docs/requirements.md §6.
- type: nfr
- content: Около 20 пользователей, до 20 000 CI и порядка 100 000 связей.

## NFR-2
- source: docs/requirements.md §6.
- type: nfr
- content: p95 списка <500 мс; графа глубины 3 <1 с; пакетного запроса 500 позиций <2 с.

## NFR-3
- source: docs/requirements.md §6.
- type: api-contract
- content: OpenAPI FastAPI; публичный префикс /api/v1.

## NFR-4
- source: docs/requirements.md §6.
- type: schema
- content: PostgreSQL 16, миграции Alembic. Применённые ревизии не изменяются согласно AGENTS.md.

## NFR-5
- source: docs/requirements.md §6.
- type: nfr
- content: docker compose up поднимает БД, API, UI и Keycloak для разработки.

## NFR-6
- source: docs/requirements.md §6.
- type: nfr
- content: Настройки через переменные окружения; секреты вне репозитория.

## NFR-7
- source: docs/requirements.md §6.
- type: nfr
- content: JSON-логи stdout; /healthz и /readyz.

## NFR-8
- source: docs/requirements.md §6.
- type: nfr
- content: Unit и интеграционные тесты на реальной PostgreSQL; покрытие сервисного слоя ≥70%.

## NFR-9
- source: docs/requirements.md §6.
- type: schema
- content: Атомарная проверка ожидаемого timestamp updated_at CI и связи; конфликт сохраняет ввод для сравнения. Проверка CI реализована в E2; проверка связей входит в E3.5. Сохранение без изменений не меняет updated_at.

## Модель и стек
- source: docs/requirements.md §4, §7; docs/architecture.md §2–§4.
- type: schema
- content: Python 3.12/FastAPI/Pydantic v2; SQLAlchemy 2 async/asyncpg; атрибуты CI и связей JSONB, JSON Schema 2020-12; частичные уникальные индексы живых записей. React 18/TypeScript/Vite, TanStack Query, React Router, Mantine, Cytoscape.js, oidc-client-ts. HTTP фронтенда только через src/api/client.ts; типы из OpenAPI.

## Направление и обход графа
- source: docs/requirements.md §4.1, FR-9, FR-10; docs/architecture.md §5.
- type: api-contract
- content: source зависит от target; downstream — зависимости, upstream — зависимые. Рекурсивный CTE в БД; влияние по propagates_impact, с путями и защитой от циклов. Членство member_of и network_flow распространяют влияние.

## Данные ИС и связей
- source: docs/requirements.md §4.1–§4.5.
- type: schema
- content: CIType, CI, RelationType, Relation, is_editors, relation_templates, неизменяемые версии и audit_events. Полные поля заданы в источнике. У связи может быть один шаблон создания, независимо от ссылок на шаблоны в rules[]; его удаление при живых ссылках запрещено. Живая обычная связь уникальна по type/source/target и значениям настроенных ключевых атрибутов (FR-32); network_flow — по направленной паре ВМ с отдельным ключом правил protocol/port, member_of — не более одной живой связи у CI. Связь с собой запрещена. Имена CI уникальны внутри типа, itsm_key — среди живых CI. ИС имеет code/kind/criticality, CI имеет ровно одно member_of кроме ИС. DNS ВМ без учёта регистра, до 253 символов; IP обязателен согласно текущему решению.

## Протоколы сетевых правил
- source: docs/requirements.md §4.5; FR-14; docs/scenarios.md С1.
- type: protocol
- content: tcp/udp/icmp/any; порт N или N-M, 1–65535; для icmp/any порт запрещён в модели. Согласовано W1: столбец port присутствует, значение обязательно для tcp/udp и пусто для icmp/any.

## Аудит и транзакции
- source: docs/requirements.md FR-16; docs/architecture.md §4; docs/scenarios.md С11.
- type: api-contract
- content: Изменение и audit.record в одной транзакции до commit; импорт — подтранзакция строки с общим import_id. История бессрочна. Согласовано W2: события каждого изменения плюс одно итоговое событие применения шаблона в общей транзакции.

## Открытые вопросы
- source: docs/requirements.md §9; docs/plan.md E1, E6, §4.
- type: nfr
- content: Корпоративный справочник/атрибуты ИС; production claims и переход на AD; обязательность IP вне импорта (пока всегда); сроки возврата отложенных функций; фильтры шума влияния. С3 уже упоминает фильтры глубины/типа связи/ИС, а детализация остаётся открытой — сохранить оба сведения при планировании E4.
