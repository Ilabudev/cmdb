# CMDB

Учёт ИТ-инфраструктуры: конфигурационные единицы (серверы, ВМ, сети, ПО), связи между ними,
граф зависимостей и анализ влияния.

Требования: [docs/requirements.md](docs/requirements.md)

Архитектура: [docs/architecture.md](docs/architecture.md)

Проверки безопасности: [docs/security-checklist.md](docs/security-checklist.md)

## Структура

```
backend/            FastAPI + SQLAlchemy 2 (async) + Alembic
  app/
    api/v1/         REST-эндпоинты: ci-types, cis, relations, audit, import/export
    core/           настройки, БД, OIDC-авторизация и роли
    models/         ORM: CIType, CI, RelationType, Relation, AuditEvent
    schemas/        Pydantic DTO
    services/       валидация атрибутов, аудит, обход графа
    seed.py         встроенные типы CI и связей
  alembic/          миграции
  tests/
frontend/           React + TypeScript + Vite + Mantine
  src/
    api/            fetch-клиент (типы генерируются из OpenAPI)
    auth/           OIDC (oidc-client-ts)
    pages/          экраны: список CI, карточка, импорт, история, типы
    components/     CIGraph (Cytoscape.js)
deploy/keycloak/    realm для разработки (роли и тестовые пользователи)
docs/               требования и проектные решения
```

## Запуск через Docker Compose

```bash
docker compose up --build
```

- UI: http://localhost:3000
- API и Swagger: http://localhost:8000/docs
- Keycloak: http://localhost:8080 (admin/admin)

Тестовые пользователи: `admin/admin`, `editor/editor`, `viewer/viewer`.

## Локальная разработка

Бэкенд (нужен `python3.12-venv`):

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
docker compose up -d db keycloak
alembic upgrade head && python -m app.seed
uvicorn app.main:app --reload
pytest
```

Полный прогон backend-тестов (NFR-8) из корня репозитория:

```bash
./scripts/test_backend.sh                 # все тесты
./scripts/test_backend.sh -q -k fixture   # выборочный прогон
```

Скрипт запускает чистую PostgreSQL 16 на случайном локальном порту, применяет миграции
и сид через общую фикстуру и удаляет контейнер после прогона. Фикстуры `db` и
`api_client` откатывают изменения после каждого теста, включая вызовы `commit()` в API.
Обычный `pytest` без `CMDB_TEST_DATABASE_URL` запускает модульные тесты и пропускает
интеграционные. Для самостоятельно запущенной отдельной тестовой БД можно указать
`CMDB_TEST_DATABASE_URL`; фикстура применит миграции и сид к указанной БД.

Для работы без Keycloak: `CMDB_AUTH_DISABLED=true` — все запросы выполняются от `dev` с ролью admin.

Фронтенд:

```bash
cd frontend
cp .env.example .env
npm install
npm run dev        # http://localhost:5173, /api проксируется на :8000
```

## Работа ИИ-агента (Claude Code и Codex)

Конфигурация агента лежит в репозитории и действует для всех, кто работает с проектом.

### Инструкции

| Файл | Назначение |
|---|---|
| [AGENTS.md](AGENTS.md) | Общие правила для Claude и Codex, включая правила для `backend/app/**/*.py`. `CLAUDE.md` импортирует этот файл |
| [.agents/skills](.agents/skills) | Навыки Codex для e2e перед коммитом и закрытия задачи Jira |
| [.codex/config.toml](.codex/config.toml) и [.codex/hooks.json](.codex/hooks.json) | MCP-серверы и хуки Codex |
| [docs/requirements.md](docs/requirements.md) | Требования FR/NFR; номера указываются в коде (`# TODO(FR-6): ...`) |
| [docs/scenarios.md](docs/scenarios.md) | Сценарии приёмки |
| Личные настройки | `~/.claude/CLAUDE.md` и `.claude/settings.local.json` (не в git) |

Локальный `AGENTS.md` приоритетнее личных глобальных инструкций. Вопросы по библиотекам агент
решает через MCP context7, а не по памяти.

### Режим и права Claude Code

Режим по умолчанию — `default`: `defaultMode` не задан, всё, чего нет в списках ниже, агент
выполняет только после подтверждения. Правила задаёт [.claude/settings.json](.claude/settings.json).

| Тип | Правило |
|---|---|
| Разрешено без вопросов | `ruff check`, `ruff format --check`, `pytest`, `git commit` (в том числе через `.venv/bin/`; перед коммитом кода действует skill `e2e-before-commit`) |
| Спрашивает | `git push`, `git commit --amend` (переписывает последний коммит, меняет его хеш) |
| Запрещено | `rm -rf` и его перестановки флагов (`-fr`, `-r -f`, `-f -r`); чтение секретов: `.env`, `.env.local`, `.env.*.local`, `.env.production` в любом каталоге (`Read` и `cat`/`head`/`tail`; `.env.example` читать можно) |

Подключённые MCP-серверы: `context7` и `jira` (пользовательский уровень), `playwright`
(проектный, [.mcp.json](.mcp.json): headless Chromium; включается в `settings.local.json` через
`enabledMcpjsonServers`).

Для Codex те же MCP-серверы заданы в [.codex/config.toml](.codex/config.toml). Jira использует
`JIRA_PERSONAL_TOKEN` из окружения. Правила работы Codex описаны в [AGENTS.md](AGENTS.md).

### Страховки Claude Code (хуки)

- **`PreToolUse` → [protect-files.sh](.claude/hooks/protect-files.sh)** блокирует правку через
  Edit/Write: `.env` и `.env.*` (кроме `.env.example`), `.git/`, `.venv/`, `node_modules/`,
  `package-lock.json` и существующих миграций Alembic. Новую ревизию создавать можно.
- **`PostToolUse`** после правки `backend/**/*.py` запускает `ruff format` и `ruff check`;
  замечания линтера возвращаются агенту, и он исправляет их сам.

Хуки защищают только инструменты правки файлов. Команды в Bash они не проверяют, поэтому
деструктивные действия ограничены правилами `deny`/`ask` выше.

Для Codex аналогичные проверки при `apply_patch` заданы в [.codex/hooks.json](.codex/hooks.json)
и [.codex/hooks/policy.py](.codex/hooks/policy.py).

### Тесты и проверка

- Перед сдачей работы агент прогоняет `pytest` и `ruff check . && ruff format --check .` (backend),
  `npm run build` (frontend). Если проверка невозможна, он сообщает об этом явно.
- Skill [e2e-before-commit](.claude/skills/e2e-before-commit/SKILL.md) перед каждым `git commit`
  запускает Playwright e2e (`frontend/e2e/`) и разрешает коммит только при зелёном прогоне.
  Исключения: коммит затрагивает только `docs/**`, `*.md`, `.claude/**` или `.gitignore`,
  либо пользователь явно сказал «без e2e». Упавшие или не запустившиеся тесты агент не обходит:
  он называет причину и спрашивает, что делать.
- Для Codex навыки находятся в [.agents/skills](.agents/skills); коммиты только с документацией и
  настройками агента (`.agents/**`, `.codex/**`) также не требуют e2e.
- Агенту запрещено ослаблять тесты (`skip`/`fixme`, правка конфига) ради зелёного прогона.

### Skills проекта

| Skill | Запуск | Что делает |
|---|---|---|
| [e2e-before-commit](.claude/skills/e2e-before-commit/SKILL.md) | автоматически перед `git commit` | запускает Playwright e2e и разрешает коммит только при зелёном прогоне |
| [task-close](.claude/skills/task-close/SKILL.md) | вручную: `/task-close CMDB-N` (`--dry-run` — только показать план) | пишет итоговое резюме в Jira, переводит задачу в Done, синхронизирует журнал `docs/memory.md` и коммитит статус; пуш не делает |

В Claude Code `task-close` помечен `disable-model-invocation: true`; в Codex неявный вызов отключён
в [.agents/skills/task-close/agents/openai.yaml](.agents/skills/task-close/agents/openai.yaml).

### Коммиты и Jira

- Заголовок: `CMDB-N type: описание` (ключ Jira, затем conventional commit; тип — английский,
  описание — русское). Нет подходящей задачи — сначала завести её.
- Строка `Co-Authored-By` в сообщение не добавляется.
- После коммита и push агент добавляет в задачу комментарий с хешем и полным текстом сообщения;
  при завершении задачи — итоговое резюме.
- `git push` всегда требует подтверждения. Force push в main/master — только с явного согласия.

### Журнал изменений

Текущий план по этапам и задачам — [roadmap](docs/roadmap.md), статусы Jira и число
коммитов по этапам плана — [progress](docs/progress.md). Задачи вне плана там показаны отдельно.
Завершённый этап Discovery и его результаты описаны в [плане](docs/plan.md).
Оба файла генерируются вместе с журналом
изменений из [docs/plan.md](docs/plan.md), Jira и истории текущей ветки Git командой
`python3 scripts/update_memory.py` и хуком перед коммитом. При недоступной Jira используется
кэш задач; вручную сгенерированные файлы не редактируют.

[docs/memory.md](docs/memory.md) генерируется из истории git скриптом
[scripts/update_memory.py](scripts/update_memory.py); вручную его не правят. Хук
[.githooks/pre-commit](.githooks/pre-commit) перед каждым коммитом обновляет журнал и добавляет его в коммит.

- Включить хуки (один раз после клонирования): `git config core.hooksPath .githooks`.
- Запись о создаваемом коммите появляется в журнале со следующим коммитом.
- Название и статус задач берутся из Jira (источник правды): нужна переменная окружения `JIRA_PERSONAL_TOKEN`
  (и `JIRA_URL`, если адрес отличается от `https://jira.ilabudev.ru`). Без токена или при недоступной Jira
  используется кэш [scripts/memory_tasks.json](scripts/memory_tasks.json), коммит не блокируется.
- Причину изменения пишите в теле сообщения коммита: оно попадает в журнал как есть.
