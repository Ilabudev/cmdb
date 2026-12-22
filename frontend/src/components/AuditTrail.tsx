import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "react-oidc-context";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import "./audit-trail.css";

type AuditEvent = {
  id: number;
  entity: string;
  entity_id: string;
  action: string;
  actor: string;
  source: string;
  import_id: string | null;
  at: string;
  changes: Record<string, { old?: unknown; new?: unknown }>;
};

const ENTITY_LABELS: Record<string, string> = {
  ci: "CI", relation: "Связь", ci_type: "Тип CI", relation_type: "Тип связи",
  is_editor: "Права на изменение", relation_template: "Шаблон связи",
};
const ACTION_LABELS: Record<string, string> = {
  create: "Создание", update: "Изменение", delete: "Удаление", restore: "Восстановление",
  add: "Добавление", remove: "Исключение",
};
const FIELD_LABELS: Record<string, string> = {
  name: "Наименование", status: "Статус", owner: "Владелец", description: "Описание",
  itsm_key: "Ключ ITSM", attributes: "Атрибуты", type_id: "Тип", tags: "Теги",
  username: "Учётная запись", deleted_at: "Дата удаления", source_id: "Источник связи",
  target_id: "Цель связи", attribute_schema: "Схема атрибутов", key_attributes: "Ключевые атрибуты",
};
const STATUS_LABELS: Record<string, string> = {
  active: "Активна", maintenance: "На обслуживании", decommissioned: "Выведена из эксплуатации",
};
const PAGE_SIZE = 50;
const DEFAULT_FILTERS = { actor: "", entity: "", entity_id: "", since: "", until: "" };
type Filters = typeof DEFAULT_FILTERS;

function formatDate(at: string) {
  return new Date(at).toLocaleString("ru-RU");
}

function displayValue(value: unknown, field: string): string {
  if (value === undefined || value === null) return "—";
  if (field === "status" && typeof value === "string" && Object.hasOwn(STATUS_LABELS, value)) return STATUS_LABELS[value];
  if (typeof value === "boolean") return value ? "Да" : "Нет";
  if (typeof value === "string") return value || '""';
  if (typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value);
}

function changesOf(event: AuditEvent) {
  return Object.entries(event.changes ?? {}).flatMap(([field, change]) => {
    if (field !== "attributes") return [{ field, label: Object.hasOwn(FIELD_LABELS, field) ? FIELD_LABELS[field] : field, old: change.old, new: change.new }];
    const old = change.old && typeof change.old === "object" ? change.old as Record<string, unknown> : {};
    const next = change.new && typeof change.new === "object" ? change.new as Record<string, unknown> : {};
    return [...new Set([...Object.keys(old), ...Object.keys(next)])]
      .map(key => ({ field: `attributes.${key}`, label: key, old: Object.hasOwn(old, key) ? old[key] : undefined, new: Object.hasOwn(next, key) ? next[key] : undefined }))
      .filter(change => JSON.stringify(change.old) !== JSON.stringify(change.new));
  });
}

function eventName(event: AuditEvent, knownNames: Map<string, string>) {
  const name = event.changes?.name?.new ?? event.changes?.name?.old;
  return typeof name === "string" ? name : knownNames.get(`${event.entity}:${event.entity_id}`) ?? event.entity_id;
}

export default function AuditTrail({ ciId }: { ciId?: string }) {
  const auth = useAuth();
  const id = useId();
  const [draft, setDraft] = useState<Filters>(DEFAULT_FILTERS);
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number>();
  const [error, setError] = useState("");
  const query = useQuery({
    queryKey: ["audit", auth.user?.profile.sub, ciId, filters, offset],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1), offset: String(offset) });
      for (const [key, value] of Object.entries(filters)) {
        if (value) params.set(key, key === "since" || key === "until" ? new Date(value).toISOString() : value.trim());
      }
      return api<AuditEvent[]>(`${ciId ? `/cis/${encodeURIComponent(ciId)}/history` : "/audit"}?${params}`, { signal });
    },
    retry: false,
  });
  const events = query.data?.slice(0, PAGE_SIZE) ?? [];
  const event = events.find(item => item.id === selected) ?? events[0];
  const knownNames = new Map<string, string>();
  for (const item of [...events].reverse()) {
    const name = item.changes?.name?.new ?? item.changes?.name?.old;
    if (typeof name === "string") knownNames.set(`${item.entity}:${item.entity_id}`, name);
  }
  const eventTypes = ciId ? ["ci", "relation", "is_editor"] : Object.keys(ENTITY_LABELS);
  const setField = (field: keyof Filters, value: string) => setDraft(previous => ({ ...previous, [field]: value }));
  const changePage = (next: number) => { setOffset(next); setSelected(undefined); };

  function apply() {
    if (draft.since && draft.until && new Date(draft.since) >= new Date(draft.until)) {
      setError("Конец периода должен быть позже начала.");
      return;
    }
    setError(""); setFilters(draft); changePage(0);
  }

  function reset() {
    setDraft(DEFAULT_FILTERS); setFilters(DEFAULT_FILTERS); setError(""); changePage(0);
  }

  return <div className="audit-trail">
    <form className="audit-filters" onSubmit={e => { e.preventDefault(); apply(); }}>
      <label>Автор<input value={draft.actor} onChange={e => setField("actor", e.target.value)} /></label>
      <label>Тип объекта<select value={draft.entity} onChange={e => setField("entity", e.target.value)}>
        <option value="">Все</option>{eventTypes.map(value => <option key={value} value={value}>{ENTITY_LABELS[value]}</option>)}
      </select></label>
      <label>Начало периода<input type="datetime-local" value={draft.since} onChange={e => setField("since", e.target.value)} /></label>
      <label>Конец периода<input type="datetime-local" value={draft.until} onChange={e => setField("until", e.target.value)} /></label>
      {!ciId && <label>ID объекта<input value={draft.entity_id} onChange={e => setField("entity_id", e.target.value)} /></label>}
      <div className="audit-actions"><button className="audit-primary" type="submit">Применить</button><button type="button" onClick={reset}>Сбросить</button></div>
      {error && <p className="audit-error" role="alert">{error}</p>}
    </form>
    {query.isPending ? <p role="status" className="audit-message">Загрузка истории изменений…</p> : query.isError ?
      <div role="alert" className="audit-message">Не удалось загрузить историю. <button type="button" onClick={() => query.refetch()}>Повторить</button></div> : events.length === 0 ?
        <div className="audit-message"><p role="status">Нет событий по заданным условиям.</p>{offset > 0 && <button type="button" onClick={() => changePage(Math.max(0, offset - PAGE_SIZE))}>Предыдущая</button>}</div> : <>
        <div className="audit-scroll"><table aria-label="Хронология изменений"><thead><tr>
          {["Выбор", "Время", "Автор", "Действие", "Тип объекта", "Объект", "Источник", "ID импорта"].map(label => <th key={label} scope="col">{label}</th>)}
        </tr></thead><tbody>{events.map(item => <tr key={item.id} className={event?.id === item.id ? "audit-selected" : ""} onClick={() => setSelected(item.id)}>
          <td><input type="radio" name={`${id}-event`} aria-label={`Выбрать событие ${formatDate(item.at)}, ${item.actor}, ${item.id}`} checked={event?.id === item.id} onChange={() => setSelected(item.id)} /></td>
          <td><time dateTime={item.at} title={item.at}>{formatDate(item.at)}</time></td><td>{item.actor}</td><td>{ACTION_LABELS[item.action] ?? item.action}</td>
          <td>{ENTITY_LABELS[item.entity] ?? item.entity}</td><td>{item.entity === "ci" ? <Link to={`/cis/${encodeURIComponent(item.entity_id)}`} onClick={e => e.stopPropagation()}>{eventName(item, knownNames)}</Link> : eventName(item, knownNames)}</td><td>{item.source}</td><td>{item.import_id ?? "—"}</td>
        </tr>)}</tbody></table></div>
        <div className="audit-paging"><span role="status">{events.length ? `Показано ${offset + 1}–${offset + events.length}` : "Нет записей на странице"}</span>
          <div className="audit-actions"><button type="button" disabled={offset === 0 || query.isFetching} onClick={() => changePage(Math.max(0, offset - PAGE_SIZE))}>Предыдущая</button><button type="button" disabled={!query.data || query.data.length <= PAGE_SIZE || query.isFetching} onClick={() => changePage(offset + PAGE_SIZE)}>Следующая</button></div>
        </div>
        {event && <section className="audit-detail" aria-live="polite"><h3>Изменённые поля</h3>
          <p>{formatDate(event.at)} · {event.actor} · {ACTION_LABELS[event.action] ?? event.action} · {eventName(event, knownNames)}</p>
          {changesOf(event).length ? <div className="audit-scroll"><table><thead><tr><th>Поле</th><th>Предыдущее значение</th><th>Новое значение</th></tr></thead>
            <tbody>{changesOf(event).map((change, index) => <tr key={`${change.field}-${index}`}><td>{change.label}</td><td>{displayValue(change.old, change.field)}</td><td>{displayValue(change.new, change.field)}</td></tr>)}</tbody></table></div> : <p>Изменённые поля отсутствуют.</p>}
        </section>}
      </>}

  </div>;
}
