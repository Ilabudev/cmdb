import { Alert, Button, Checkbox, Group, Select, Stack, TextInput, Textarea } from "@mantine/core";
import { AttributeInput, displayValue, type SchemaField } from "./CIFields";
import { useState } from "react";
import { ApiError, api } from "../api/client";

export const kinds = { business: "Прикладная", infrastructure: "Служебная" };
export const criticalities = { mission_critical: "Миссионно-критичная", business_critical: "Бизнес-критичная", business_operational: "Бизнес-операционная", office: "Офисная" };
export const statuses = { planned: "Запланирована", active: "Активная", maintenance: "Обслуживание", decommissioned: "Выведена из эксплуатации" };
export const options = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }));
export type SystemCI = { id: string; type_id: number; name: string; status: string; owner: string | null; description: string | null; itsm_key: string | null; attributes: Record<string, unknown>; updated_at: string; deleted_at?: string; tags: string[] };
export type SystemType = { id: number; code: string; name: string; attribute_schema?: { properties?: Record<string, SchemaField>; required?: string[] } };

export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (typeof error.detail === "string") return error.detail;
    if (error.detail && typeof error.detail === "object") {
      const detail = error.detail as { message?: string };
      if (detail.message) return detail.message;
      return JSON.stringify(error.detail);
    }
  }
  return "Не удалось выполнить действие. Повторите попытку.";
}

type EditableSystem = Pick<SystemCI, "name" | "status" | "owner" | "description" | "itsm_key" | "attributes">;
const fieldLabels: Record<keyof Omit<EditableSystem, "attributes">, string> = { name: "Наименование", status: "Статус", owner: "Владелец", description: "Описание", itsm_key: "Ключ ITSM" };
const attributeLabels: Record<string, string> = { code: "Код ИС", kind: "Вид ИС", criticality: "Критичность", business_owner: "Бизнес-владелец", support_group: "Группа поддержки", sla: "SLA", personal_data: "Обработка персональных данных" };
type Difference = { id: string; label: string; draft: unknown; latest: unknown; original: unknown; apply: (draft: EditableSystem, value: unknown) => EditableSystem };
function equals(first: unknown, second: unknown) { return JSON.stringify(first) === JSON.stringify(second); }
function compare(draft: EditableSystem, latest: SystemCI, base: SystemCI, type: SystemType): Difference[] {
  const differences: Difference[] = [];
  for (const field of Object.keys(fieldLabels) as (keyof typeof fieldLabels)[]) {
    if (equals(draft[field], latest[field])) continue;
    differences.push({ id: field, label: fieldLabels[field], draft: draft[field], latest: latest[field], original: base[field], apply: (current, value) => ({ ...current, [field]: value }) });
  }
  for (const field of new Set([...Object.keys(draft.attributes), ...Object.keys(latest.attributes)])) {
    if (equals(draft.attributes[field], latest.attributes[field])) continue;
    differences.push({ id: `attribute:${field}`, label: attributeLabels[field] || type.attribute_schema?.properties?.[field]?.title || field, draft: draft.attributes[field], latest: latest.attributes[field], original: base.attributes[field], apply: (current, value) => {
      const attributes = { ...current.attributes };
      if (value === undefined) delete attributes[field]; else attributes[field] = value;
      return { ...current, attributes };
    } });
  }
  return differences;
}

export default function InformationSystemForm({ system, type, onSaved, onCancel }: { system?: SystemCI; type: SystemType; onSaved: (system: SystemCI) => void; onCancel: () => void }) {
  const [name, setName] = useState(system?.name ?? "");
  const [status, setStatus] = useState(system?.status ?? "active");
  const [owner, setOwner] = useState(system?.owner ?? "");
  const [description, setDescription] = useState(system?.description ?? "");
  const [itsm, setItsm] = useState(system?.itsm_key ?? "");
  const [attributes, setAttributes] = useState<Record<string, unknown>>(system?.attributes ?? { code: "", kind: "business", criticality: "business_operational" });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [base, setBase] = useState(system);
  const [restoring] = useState(!!system?.deleted_at);
  const [conflict, setConflict] = useState<{ latest: SystemCI; draft: EditableSystem; differences: Difference[] } | null>(null);
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const [deleted, setDeleted] = useState(false);
  const get = (key: string) => String(attributes[key] ?? "");
  function set(key: string, value: unknown) { setAttributes(current => { const next = { ...current }; if (value === undefined) delete next[key]; else next[key] = value; return next; }); }
  const codeError = error instanceof ApiError ? (error.detail as { attributes?: { code?: string } } | null)?.attributes?.code : undefined;

  async function save() {
    if (pending || deleted) return;
    setPending(true); setError(null);
    const body: EditableSystem = { name: name.trim(), status, owner: owner.trim() || null, description: description.trim() || null, itsm_key: itsm.trim() || null, attributes: { ...attributes, code: get("code").trim() } };
    try {
      if (restoring && base) {
        const result = await api<{ ci: SystemCI }>(`/cis/${base.id}/restore`, { method: "POST", body: JSON.stringify({ ...body, updated_at: base.updated_at }) });
        onSaved(result.ci);
      } else {
        const result = await api<SystemCI>(base ? `/cis/${base.id}` : "/cis", { method: base ? "PATCH" : "POST", body: JSON.stringify(base ? { ...body, updated_at: base.updated_at } : { ...body, type_id: type.id }) });
        onSaved(result);
      }
    } catch (err) {
      if (base && err instanceof ApiError && err.status === 409 && typeof err.detail === "object" && err.detail !== null) {
        const detail = err.detail as { code?: string; current?: SystemCI };
        if (detail.code === "ci_conflict" && detail.current) {
          const differences = compare(body, detail.current, base, type);
          setChosen(Object.fromEntries(differences.map(item => [item.id, !equals(item.draft, item.original)])));
          setConflict({ latest: detail.current, draft: body, differences });
        } else {
          if (detail.code === "ci_deleted") setDeleted(true);
          setError(err);
        }
      } else setError(err);
    }
    finally { setPending(false); }
  }

  function applyComparison() {
    if (!conflict) return;
    const merged = conflict.differences.reduce((draft, item) => item.apply(draft, chosen[item.id] ? item.draft : item.latest), conflict.draft);
    setName(merged.name); setStatus(merged.status); setOwner(merged.owner ?? "");
    setDescription(merged.description ?? ""); setItsm(merged.itsm_key ?? ""); setAttributes(merged.attributes);
    setBase(conflict.latest); setConflict(null);
  }

  if (conflict) return <Stack gap="sm">
    <section role="alert" aria-label="Конфликт изменений">
      <h3>Запись изменена другим пользователем</h3>
      <p>Сравните значения, выберите итоговые и повторите сохранение.</p>
      {conflict.differences.map(item => <fieldset className="is-conflict" key={item.id}><legend>{item.label}</legend>
        <label><input type="radio" name={item.id} checked={chosen[item.id] === true} onChange={() => setChosen(current => ({ ...current, [item.id]: true }))} /> Мой ввод: {displayValue(item.draft)}</label>
        <label><input type="radio" name={item.id} checked={chosen[item.id] !== true} onChange={() => setChosen(current => ({ ...current, [item.id]: false }))} /> Актуальное: {displayValue(item.latest)}</label>
      </fieldset>)}
    </section>
    <Group justify="flex-end"><Button variant="default" onClick={onCancel}>Отмена</Button><Button color="#395e66" onClick={applyComparison}>Применить выбор</Button></Group>
  </Stack>;

  return <form onSubmit={event => { event.preventDefault(); if (!deleted) void save(); }}>
    <Stack gap="sm">
      {error != null && <Alert color="red" role="alert">{deleted ? "CI удалён. Введённые значения доступны для копирования." : errorText(error)}</Alert>}
      <TextInput label="Наименование" required maxLength={255} value={name} onChange={event => setName(event.currentTarget.value)} />
      <TextInput label="Код ИС" required value={get("code")} error={codeError} onChange={event => set("code", event.currentTarget.value)} />
      <Select label="Вид ИС" required allowDeselect={false} data={options(kinds)} value={get("kind")} onChange={value => set("kind", value)} />
      <Select label="Критичность" required allowDeselect={false} data={options(criticalities)} value={get("criticality")} onChange={value => set("criticality", value)} />
      <Select label="Статус" required allowDeselect={false} data={options(statuses)} value={status} onChange={value => value && setStatus(value)} />
      <TextInput label="Владелец" value={owner} onChange={event => setOwner(event.currentTarget.value)} />
      <TextInput label="Бизнес-владелец" value={get("business_owner")} onChange={event => set("business_owner", event.currentTarget.value)} />
      <TextInput label="Группа поддержки" value={get("support_group")} onChange={event => set("support_group", event.currentTarget.value)} />
      <TextInput label="SLA" value={get("sla")} onChange={event => set("sla", event.currentTarget.value)} />
      <TextInput label="Ключ ITSM" value={itsm} onChange={event => setItsm(event.currentTarget.value)} />
      <Textarea label="Описание" value={description} onChange={event => setDescription(event.currentTarget.value)} />
      <Checkbox label="Обработка персональных данных" checked={attributes.personal_data === true} onChange={event => set("personal_data", event.currentTarget.checked)} />
      {Object.entries(type.attribute_schema?.properties ?? {}).filter(([name]) => !["code", "kind", "criticality", "business_owner", "support_group", "sla", "personal_data"].includes(name)).map(([field, schema]) => <AttributeInput key={field} field={field} schema={schema} required={type.attribute_schema?.required?.includes(field) ?? false} value={attributes[field]} onChange={value => set(field, value)} />)}
      <Group justify="flex-end"><Button variant="default" onClick={onCancel} disabled={pending}>Отмена</Button><Button type="submit" color="#395e66" loading={pending} disabled={deleted || !name.trim() || !get("code").trim()}>{restoring ? "Восстановить" : "Сохранить"}</Button></Group>
    </Stack>
  </form>;
}
