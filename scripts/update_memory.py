#!/usr/bin/env python3
"""Пересобирает автоматическую часть docs/memory.md из истории git.

Всё между маркерами AUTO_START и AUTO_END заменяется целиком; текст до и после
маркеров не трогается. Скрипт идемпотентен: без новых коммитов файл не меняется.
Задачи из memory_tasks.json без коммитов выводятся в конце, в блоке «Задачи без коммитов».
Источник правды по названию и статусу задач — Jira: при запуске скрипт запрашивает задачи
проекта через REST API и обновляет кэш scripts/memory_tasks.json (ключ -> {title, status}).
Токен — в переменной окружения JIRA_PERSONAL_TOKEN, адрес — JIRA_URL. Нет токена или Jira
недоступна — используется кэш, скрипт не падает. Флаг --no-jira отключает запрос.
"""

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMORY = ROOT / "docs" / "memory.md"
ROADMAP = ROOT / "docs" / "roadmap.md"
PROGRESS = ROOT / "docs" / "progress.md"
PLAN = ROOT / "docs" / "plan.md"
FEATURES = ROOT / "docs" / "features.md"
TASKS = ROOT / "scripts" / "memory_tasks.json"

JIRA_URL = os.environ.get("JIRA_URL", "https://jira.ilabudev.ru").rstrip("/")
JIRA_PROJECT = "CMDB"
JIRA_TIMEOUT = 5  # секунд; хук не должен заметно задерживать коммит

AUTO_START = (
    "<!-- auto:start — генерируется scripts/update_memory.py, не править вручную -->"
)
AUTO_END = "<!-- auto:end -->"

# Разделители вывода git log: поля — 0x1f, записи — 0x1e.
FORMAT = "%ad%x1f%s%x1f%b%x1e"
SUBJECT_RE = re.compile(r"^(?P<key>[A-Z][A-Z0-9_]*-\d+)\s+(?P<rest>.*)$")
TYPE_RE = re.compile(r"^(?P<type>[a-z]+)(\([^)]*\))?!?:\s*(?P<text>.*)$")
TRAILER_RE = re.compile(r"^(Co-Authored-By|Signed-off-by):", re.IGNORECASE)
NO_TASK = "Без задачи"
NO_COMMITS = "Задачи без коммитов"


def git_log() -> list[dict]:
    """Коммиты текущей ветки от старых к новым."""
    out = subprocess.run(
        ["git", "log", "--reverse", f"--format={FORMAT}", "--date=short"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    commits = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if not record.strip():
            continue
        date, subject, body = record.split("\x1f", 2)
        match = SUBJECT_RE.match(subject)
        key = match["key"] if match else NO_TASK
        rest = match["rest"] if match else subject
        type_match = TYPE_RE.match(rest)
        text = type_match["text"] if type_match else rest
        commits.append(
            {
                "date": date,
                "key": key,
                "text": text,
                # Тело коммита без трейлеров; строки склеиваем в одно предложение.
                "body": " ".join(
                    " ".join(line.split())
                    for line in body.splitlines()
                    if not TRAILER_RE.match(line)
                ).strip(),
            }
        )
    return commits


def load_tasks() -> dict[str, dict[str, str]]:
    try:
        return json.loads(TASKS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def fetch_jira_tasks() -> dict[str, dict[str, str]] | None:
    """Задачи проекта из Jira; None, если токена нет или Jira недоступна."""
    token = os.environ.get("JIRA_PERSONAL_TOKEN")
    if not token:
        print(
            "предупреждение: JIRA_PERSONAL_TOKEN не задан, статусы взяты из кэша",
            file=sys.stderr,
        )
        return None
    tasks: dict[str, dict[str, str]] = {}
    start = 0
    try:
        while True:
            query = urllib.parse.urlencode(
                {
                    "jql": f"project = {JIRA_PROJECT}",
                    "fields": "summary,status",
                    "startAt": start,
                    "maxResults": 100,
                }
            )
            request = urllib.request.Request(
                f"{JIRA_URL}/rest/api/2/search?{query}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(request, timeout=JIRA_TIMEOUT) as response:
                data = json.load(response)
            for issue in data["issues"]:
                fields = issue["fields"]
                tasks[issue["key"]] = {
                    "title": fields["summary"],
                    "status": fields["status"]["name"],
                }
            start += len(data["issues"])
            if not data["issues"] or start >= data["total"]:
                return tasks
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        # Токен в сообщение не попадает: печатаем только тип и текст ошибки.
        print(
            f"предупреждение: Jira недоступна ({exc}), статусы взяты из кэша",
            file=sys.stderr,
        )
        return None


def save_tasks(tasks: dict[str, dict[str, str]]) -> None:
    ordered = {k: tasks[k] for k in sorted(tasks, key=issue_number)}
    new = json.dumps(ordered, ensure_ascii=False, indent=2) + "\n"
    if not TASKS.exists() or TASKS.read_text(encoding="utf-8") != new:
        TASKS.write_text(new, encoding="utf-8")
        print(f"{TASKS.relative_to(ROOT)} обновлён из Jira")


def issue_number(key: str) -> int:
    return int(key.rsplit("-", 1)[1]) if key != NO_TASK else -1


def render(commits: list[dict], tasks: dict[str, dict[str, str]]) -> str:
    by_date: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for c in commits:
        by_date[c["date"]][c["key"]].append(c)

    lines = []
    for date in sorted(by_date, reverse=True):
        lines += [f"## {date}", ""]
        # Внутри даты: новые задачи выше, «Без задачи» — в конце.
        keys = sorted(by_date[date], key=lambda k: (k == NO_TASK, -issue_number(k)))
        for key in keys:
            task = tasks.get(key, {})
            if key == NO_TASK:
                lines += [f"### {NO_TASK}", ""]
            else:
                title = task.get("title")
                lines += [f"### {key} — {title}" if title else f"### {key}"]
                if "status" in task:
                    lines += [f"Статус: {task['status']}", ""]
                else:
                    print(
                        f"предупреждение: нет задачи {key} в {TASKS.name}",
                        file=sys.stderr,
                    )
                    lines.append("")
            # Внутри задачи: новые коммиты выше.
            for c in reversed(by_date[date][key]):
                entry = f"- {c['text']}"
                if c["body"]:
                    entry += f". {c['body']}"
                lines.append(entry)
            lines.append("")

    # Задачи из memory_tasks.json, по которым ещё нет коммитов.
    with_commits = {c["key"] for c in commits}
    pending = sorted(
        (k for k in tasks if k not in with_commits), key=issue_number, reverse=True
    )
    if pending:
        lines += [f"## {NO_COMMITS}", ""]
        for key in pending:
            task = tasks[key]
            lines += [
                f"### {key} — {task.get('title', '')}".rstrip(" —"),
                f"Статус: {task.get('status', '—')}",
                "",
            ]
    return "\n".join(lines).rstrip("\n")


def plan_stages() -> list[tuple[str, str, list[tuple[str, str, str]]]]:
    """Читает этапы и задачи из таблиц плана, не дублируя план вручную."""
    stages = []
    stage = None
    items = []
    for line in PLAN.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^## ([DE]\d+)\. (.+)$", line)
        if match:
            if stage:
                stages.append((*stage, items))
            stage = match.group(1), match.group(2)
            items = []
        elif stage and stage[0] in {"D0", "D1", "E0"} and line.startswith("| CMDB-"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) == 2:
                items.append((cells[0], cells[1], cells[0]))
        elif stage and line.startswith("| E"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) >= 6 and re.fullmatch(r"E\d+\.\d+", cells[0]):
                items.append((cells[0], cells[1], cells[5]))
    if stage:
        stages.append((*stage, items))
    return stages


def table_rows(path: Path, pattern: str) -> list[list[str]]:
    """Строки Markdown-таблиц с заданным форматом идентификатора."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| "):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if re.fullmatch(pattern, cells[0]):
            rows.append(cells)
    return rows


def feature_plan(
    stages: list[tuple[str, str, list[tuple[str, str, str]]]],
) -> list[dict]:
    """Объединяет поставку из плана, реестр фич и Jira технических работ."""
    registry = {row[0]: row for row in table_rows(FEATURES, r"F-\d+") if len(row) == 6}
    work_jira = {item_id: jira for _, _, items in stages for item_id, _, jira in items}
    product_stages = {row[0] for row in table_rows(PLAN, r"P\d+")}
    ux = {}
    for row in table_rows(FEATURES, r"F-\d+(?:–F-\d+)?"):
        if len(row) != 3:
            continue
        first, *last = re.findall(r"\d+", row[0])
        for number in range(int(first), int(last[0] if last else first) + 1):
            ux[f"F-{number:02d}"] = row[1]
    planned = table_rows(PLAN, r"F-\d+")
    if len(planned) != len(registry) or {row[0] for row in planned} != set(registry):
        raise ValueError("Реестр фич и продуктовый план не совпадают")

    result = []
    for feature_id, stage, depends, nfr, work, jira, readiness in planned:
        if stage not in product_stages:
            raise ValueError(f"Неизвестный этап {stage} у {feature_id}")
        if set(re.findall(r"F-\d+", depends)) - registry.keys():
            raise ValueError(f"Неизвестная зависимость у {feature_id}")
        _, group, name, _, fr, scenarios = registry[feature_id]
        work_ids = work.split(", ")
        references = [jira, *(work_jira[item_id] for item_id in work_ids)]
        keys = sorted(
            set(re.findall(r"CMDB-\d+", " ".join(references))), key=issue_number
        )
        result.append(
            {
                "id": feature_id,
                "stage": stage,
                "group": group,
                "name": name,
                "depends": depends,
                "fr": fr,
                "nfr": nfr,
                "scenarios": scenarios,
                "work": work,
                "jira": keys,
                "readiness": readiness,
                "ux": ux.get(feature_id, "Не оценивался"),
            }
        )
    return result


def jira_refs(keys: list[str], tasks: dict[str, dict[str, str]]) -> str:
    return (
        ", ".join(
            f"[{key}](https://jira.ilabudev.ru/browse/{key})"
            f" ({tasks.get(key, {}).get('status', 'нет в кэше')})"
            for key in keys
        )
        or "—"
    )


def render_roadmap(tasks: dict[str, dict[str, str]]) -> str:
    lines = [
        "# Roadmap CMDB",
        "",
        (
            "Источник поставки и готовности — [план](plan.md), FR и сценариев — "
            "[реестр фич](features.md), статусов связанных работ — Jira."
        ),
        "",
        "## Продуктовая поставка",
        "",
        (
            "Готовность фичи отражает подтверждённый результат. Статусы Jira в отдельном "
            "столбце относятся к работам, включая завершённое ядро и UX-проектирование."
        ),
        "",
        (
            "Общие NFR-3–8 действуют для всех фич по применимости. "
            "Дополнительные NFR приведены в таблице."
        ),
        "",
    ]
    stages = plan_stages()
    features = feature_plan(stages)
    for stage, title, prerequisites, acceptance in table_rows(PLAN, r"P\d+"):
        lines += [
            f"### {stage}. {title}",
            "",
            f"Предусловия — {prerequisites}. Приёмка — {acceptance}.",
            "",
            "| Фича | Группа | Зависит от | FR | NFR дополнительно | Сценарии | Работы | Jira (статус) | UX | Готовность |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for feature in features:
            if feature["stage"] != stage:
                continue
            lines.append(
                f"| {feature['id']} — {feature['name']} | {feature['group']} | {feature['depends']} | "
                f"{feature['fr']} | {feature['nfr']} | {feature['scenarios']} | "
                f"{feature['work']} | {jira_refs(feature['jira'], tasks)} | "
                f"{feature['ux']} | {feature['readiness']} |"
            )
        lines.append("")
    lines += ["## Технический план и история работ", ""]
    for code, title, items in stages:
        lines += [f"### {code}. {title}", ""]
        if not items:
            lines += ["Подробности — в плане.", ""]
            continue
        lines += ["| Задача | Работа | Jira | Статус |", "|---|---|---|---|"]
        for item_id, work, jira in items:
            keys = re.findall(r"CMDB-\d+", jira)
            refs = (
                ", ".join(
                    f"[{key}](https://jira.ilabudev.ru/browse/{key})" for key in keys
                )
                or "—"
            )
            statuses = (
                ", ".join(
                    tasks.get(key, {}).get("status", "нет в кэше") for key in keys
                )
                or "не заведена"
            )
            lines.append(
                f"| {item_id} | {work.replace('|', '&#124;')} | {refs} | {statuses} |"
            )
        lines.append("")
    return "\n".join(lines).rstrip()


def render_progress(commits: list[dict], tasks: dict[str, dict[str, str]]) -> str:
    counts = defaultdict(int)
    for task in tasks.values():
        counts[task.get("status", "Неизвестно")] += 1
    committed = defaultdict(int)
    for commit in commits:
        if commit["key"] != NO_TASK:
            committed[commit["key"]] += 1
    lines = [
        "# Progress CMDB",
        "",
        "Статусы — Jira (при недоступности — кэш); коммиты — текущая ветка Git.",
        "",
        "## Сводка",
        "",
        "| Статус | Задач |",
        "|---|---:|",
    ]
    for status, count in sorted(counts.items()):
        lines.append(f"| {status} | {count} |")
    stages = plan_stages()
    features = feature_plan(stages)
    readiness_counts = defaultdict(int)
    for feature in features:
        readiness_counts[feature["readiness"]] += 1
    lines += [
        "",
        "## Готовность фич MVP",
        "",
        (
            "Оценка — по подтверждённому состоянию в плане. "
            "Статусы отдельных задач Jira не определяют готовность фичи."
        ),
        "",
        "| Готовность | Фич |",
        "|---|---:|",
    ]
    for readiness, count in sorted(readiness_counts.items()):
        lines.append(f"| {readiness} | {count} |")
    lines += [
        "",
        "| Этап | Фича | Готовность | Связанные работы Jira |",
        "|---|---|---|---|",
    ]
    for feature in features:
        lines.append(
            f"| {feature['stage']} | {feature['id']} — {feature['name']} | "
            f"{feature['readiness']} | {jira_refs(feature['jira'], tasks)} |"
        )
    linked = set()
    lines += ["", "## Технические работы"]
    for stage, title, items in stages:
        by_key = defaultdict(list)
        for item_id, _, jira in items:
            for key in re.findall(r"CMDB-\d+", jira):
                by_key[key].append(item_id)
        if not by_key:
            continue
        lines += [
            "",
            f"### {stage}. {title}",
            "",
            "| Jira | Пункты плана | Статус | Коммитов |",
            "|---|---|---|---:|",
        ]
        for key in sorted(by_key, key=issue_number):
            linked.add(key)
            task = tasks.get(key)
            label = f"[{key}](https://jira.ilabudev.ru/browse/{key})"
            if task:
                label += f" — {task['title']}"
            points = ", ".join(by_key[key]) if stage not in {"D0", "D1", "E0"} else "—"
            status = task["status"] if task else "нет в кэше"
            lines.append(f"| {label} | {points} | {status} | {committed[key]} |")
    unlinked = sorted(tasks.keys() - linked, key=issue_number)
    if unlinked:
        lines += [
            "",
            "## Вне технического плана",
            "",
            "| Jira | Статус | Коммитов |",
            "|---|---|---:|",
        ]
        for key in unlinked:
            lines.append(
                f"| [{key}](https://jira.ilabudev.ru/browse/{key}) — {tasks[key]['title']} | {tasks[key]['status']} | {committed[key]} |"
            )
    return "\n".join(lines).rstrip()


def update_generated(path: Path, body: str) -> None:
    new = body + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != new:
        path.write_text(new, encoding="utf-8")
        print(f"{path.relative_to(ROOT)} обновлён")


def main() -> int:
    text = MEMORY.read_text(encoding="utf-8")
    if AUTO_START not in text or AUTO_END not in text:
        print(f"ошибка: в {MEMORY} нет маркеров auto:start / auto:end", file=sys.stderr)
        return 1
    head, rest = text.split(AUTO_START, 1)
    _, tail = rest.split(AUTO_END, 1)
    tasks = load_tasks()
    if "--no-jira" not in sys.argv:
        fresh = fetch_jira_tasks()
        if fresh:
            tasks = fresh
            save_tasks(tasks)
    commits = git_log()
    body = render(commits, tasks)
    new = f"{head}{AUTO_START}\n\n{body}\n\n{AUTO_END}{tail}"
    if new != text:
        MEMORY.write_text(new, encoding="utf-8")
        print(f"{MEMORY.relative_to(ROOT)} обновлён")
    update_generated(ROADMAP, render_roadmap(tasks))
    update_generated(PROGRESS, render_progress(commits, tasks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
