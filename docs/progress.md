# Progress CMDB

Статусы — Jira (при недоступности — кэш); коммиты — текущая ветка Git.

## Сводка

| Статус | Задач |
|---|---:|
| Done | 21 |
| In Progress | 4 |
| Open | 1 |
| To Do | 1 |

## Готовность фич MVP

Оценка — по подтверждённому состоянию в плане. Статусы отдельных задач Jira не определяют готовность фичи.

| Готовность | Фич |
|---|---:|
| Готово | 1 |
| Запланировано | 7 |
| Частично | 15 |

| Этап | Фича | Готовность | Связанные работы Jira |
|---|---|---|---|
| P1 | F-23 — [Вход и разграничение доступа](features/access-security/F-23/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-18 — [Аудит изменений](features/audit/F-18/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-01 — Реестр ИС | Готово | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done), [CMDB-22](https://jira.ilabudev.ru/browse/CMDB-22) (In Progress), [CMDB-26](https://jira.ilabudev.ru/browse/CMDB-26) (Done) |
| P1 | F-02 — [Просмотр состава ИС](features/information-systems/F-02/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done), [CMDB-22](https://jira.ilabudev.ru/browse/CMDB-22) (In Progress) |
| P1 | F-03 — [Просмотр карточки ИС](features/information-systems/F-03/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done), [CMDB-22](https://jira.ilabudev.ru/browse/CMDB-22) (In Progress) |
| P1 | F-04 — [Управление ИС](features/information-systems/F-04/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-05 — [Управление правами ИС](features/information-systems/F-05/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-08 — [Реестр и поиск CI](features/configuration-items/F-08/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-09 — [Карточка CI](features/configuration-items/F-09/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-10 — [Управление CI и жизненным циклом](features/configuration-items/F-10/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-19 — [Управление типами CI](features/administration/F-19/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P1 | F-20 — [Управление типами связей](features/administration/F-20/README.md) | Частично | [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) (Done) |
| P2 | F-11 — Управление логическими связями | Частично | — |
| P2 | F-07 — Управление сетевыми правилами | Частично | — |
| P2 | F-06 — Перечень сетевых взаимодействий ИС | Запланировано | [CMDB-21](https://jira.ilabudev.ru/browse/CMDB-21) (Done) |
| P3 | F-12 — Граф окружения CI | Частично | — |
| P3 | F-13 — Анализ влияния изменений | Частично | — |
| P4 | F-16 — Импорт ВМ | Запланировано | — |
| P4 | F-17 — Импорт сетевых взаимодействий | Запланировано | — |
| P5 | F-14 — Управление шаблонами | Запланировано | — |
| P5 | F-15 — Применение шаблонов | Запланировано | — |
| P6 | F-21 — Определение ИС по CI | Запланировано | — |
| P6 | F-22 — Пакетное определение ИС | Запланировано | — |

## Технические работы

### D0. Discovery (выполнено)

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-2](https://jira.ilabudev.ru/browse/CMDB-2) — Проработка требований для CMDB | — | Done | 0 |

### D1. Продуктовое и UX-проектирование

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-16](https://jira.ilabudev.ru/browse/CMDB-16) — Подключить GSD Core и согласовать существующую документацию проекта, пройти этап discuss для фазы E2 | — | Done | 6 |
| [CMDB-17](https://jira.ilabudev.ru/browse/CMDB-17) — Разработать дизайн-систему интерфейса CMDB | — | Done | 1 |
| [CMDB-18](https://jira.ilabudev.ru/browse/CMDB-18) — Разработать продуктовую стратегию CMDB | — | Done | 3 |
| [CMDB-19](https://jira.ilabudev.ru/browse/CMDB-19) — Подготовить продуктовое описание CMDB (product.md) | — | Done | 2 |
| [CMDB-21](https://jira.ilabudev.ru/browse/CMDB-21) — UX и макет интерфейса сетевых взаимодействий ИС (С10) | — | Done | 4 |
| [CMDB-22](https://jira.ilabudev.ru/browse/CMDB-22) — UX и макеты раздела «Информационные системы» и навигации CMDB | — | In Progress | 1 |
| [CMDB-23](https://jira.ilabudev.ru/browse/CMDB-23) — Актуализация продуктового roadmap на основе реестра фич | — | In Progress | 2 |

### E0. Основа (сделано)

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-1](https://jira.ilabudev.ru/browse/CMDB-1) — Подготовка окружения | — | Done | 1 |
| [CMDB-3](https://jira.ilabudev.ru/browse/CMDB-3) — Подключение к gitlab | — | Done | 1 |
| [CMDB-4](https://jira.ilabudev.ru/browse/CMDB-4) — Уточнение CLAUDE.md проекта | — | Done | 3 |
| [CMDB-6](https://jira.ilabudev.ru/browse/CMDB-6) — Переименовать CLAUDE.md в AGENTS.md | — | Done | 3 |
| [CMDB-7](https://jira.ilabudev.ru/browse/CMDB-7) — Подключить MCP Playwright и настроить e2e-тесты (Playwright) | — | Done | 3 |
| [CMDB-8](https://jira.ilabudev.ru/browse/CMDB-8) — Skill e2e-before-commit: запуск e2e-тестов перед git commit | — | Done | 1 |
| [CMDB-9](https://jira.ilabudev.ru/browse/CMDB-9) — Доработка ДЗ 1 по итогам замечаний проверяющего | — | Done | 14 |

### E1. Модель данных и первая миграция

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-5](https://jira.ilabudev.ru/browse/CMDB-5) — Модели и первая миграция Alembic по требованиям v0.2 | E1.1, E1.2, E1.3, E1.4, E1.5, E1.6, E1.7 | Done | 2 |

### E2. Ядро: аудит, права, типы, ИС, CI

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-20](https://jira.ilabudev.ru/browse/CMDB-20) — E2. Реализовать ядро CMDB: аудит, права, типы, ИС и CI | E2.1, E2.2, E2.3, E2.4, E2.5, E2.6, E2.7, E2.8, E2.9, E2.10, E2.11 | Done | 8 |

### E8. Фронтенд

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-26](https://jira.ilabudev.ru/browse/CMDB-26) — F-01 — Реестр ИС | E8.13 | Done | 3 |

### E9. Эксплуатационные требования и приёмка

| Jira | Пункты плана | Статус | Коммитов |
|---|---|---|---:|
| [CMDB-2](https://jira.ilabudev.ru/browse/CMDB-2) — Проработка требований для CMDB | E9.6 | Done | 0 |

## Вне технического плана

| Jira | Статус | Коммитов |
|---|---|---:|
| [CMDB-10](https://jira.ilabudev.ru/browse/CMDB-10) — Автоматическое обновление docs/memory.md (скрипт по git log + pre-commit хук) | Done | 6 |
| [CMDB-11](https://jira.ilabudev.ru/browse/CMDB-11) — Синхронизация статусов задач в docs/memory.md с Jira | Done | 3 |
| [CMDB-12](https://jira.ilabudev.ru/browse/CMDB-12) — Адаптация настроек под codex | To Do | 1 |
| [CMDB-13](https://jira.ilabudev.ru/browse/CMDB-13) — Настроить интеграцию Codex с Claude-Mem | Done | 1 |
| [CMDB-14](https://jira.ilabudev.ru/browse/CMDB-14) — Добавить журналы roadmap и progress для проекта | Done | 2 |
| [CMDB-15](https://jira.ilabudev.ru/browse/CMDB-15) — Добавить документацию архитектуры и чек-лист безопасности | Done | 2 |
| [CMDB-24](https://jira.ilabudev.ru/browse/CMDB-24) — Детализация пользовательских историй F-01 — Реестр ИС | In Progress | 1 |
| [CMDB-25](https://jira.ilabudev.ru/browse/CMDB-25) — ИС, CI, доступ, аудит и настройки типов | Open | 0 |
| [CMDB-27](https://jira.ilabudev.ru/browse/CMDB-27) — P1 — завершение ИС, CI, доступа, аудита и настроек типов | In Progress | 1 |
