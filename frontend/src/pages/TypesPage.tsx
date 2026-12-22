import { useState } from "react";
import { Modal } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { useRole } from "../auth/roles";
import TypeSchemaEditor, { type Schema } from "../components/TypeSchemaEditor";
import "./types.css";

type Pair = { source: string; target: string };
type BaseType = { id: number; code: string; name: string; attribute_schema: Schema; is_system: boolean };
type CIType = BaseType & { description: string | null; icon: string | null };
type RelationType = BaseType & { reverse_name: string; allowed_pairs: Pair[]; key_attributes: string[]; propagates_impact: boolean };
type Kind = "ci" | "relation";
type Draft = Omit<CIType, "id" | "is_system"> & Omit<RelationType, "id" | "is_system">;
type Report = {
  compatible: boolean; affected_count: number; confirmation_token: string | null;
  conflicts: { id: string; name?: string; fields: Record<string, string> }[];
  removals: { id: string; name?: string; fields: string[]; values: { field: string; value: unknown }[] }[];
};
const endpoints = { ci: "/ci-types", relation: "/relation-types" };
const emptyDraft: Draft = { code: "", name: "", description: null, icon: null, attribute_schema: { type: "object", properties: {}, required: [] }, reverse_name: "", allowed_pairs: [], key_attributes: [], propagates_impact: true };

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (typeof error.detail === "string") return error.detail;
    if (Array.isArray(error.detail)) return error.detail.map(item => `${item.loc?.join(".") ?? ""}: ${item.msg ?? JSON.stringify(item)}`).join("; ");
    if (error.detail && typeof error.detail === "object") return Object.entries(error.detail).map(([field, reason]) => `${field}: ${typeof reason === "string" ? reason : JSON.stringify(reason)}`).join("; ");
  }
  return "Не удалось выполнить операцию. Повторите попытку.";
}

function payload(draft: Draft, kind: Kind, creating: boolean) {
  const common = { ...(creating ? { code: draft.code } : {}), name: draft.name, attribute_schema: draft.attribute_schema };
  return kind === "ci" ? { ...common, description: draft.description, icon: draft.icon } : {
    ...common, reverse_name: draft.reverse_name, allowed_pairs: draft.allowed_pairs,
    key_attributes: draft.key_attributes, propagates_impact: draft.propagates_impact,
  };
}

function ChangeReport({ report }: { report: Report }) {
  return <section className="type-report" role="status">
    <h3>{report.compatible ? "Проверка совместимости пройдена" : "Изменения несовместимы с данными"}</h3>
    {report.conflicts.length > 0 && <><p>Исправьте записи или измените схему, затем повторите проверку.</p><ul>{report.conflicts.map(conflict => <li key={conflict.id}>
      <strong>{conflict.name ?? conflict.id}</strong>{conflict.name && <small> ({conflict.id})</small>}
      <ul>{Object.entries(conflict.fields).map(([field, reason]) => <li key={field}>{field}: {reason}</li>)}</ul>
    </li>)}</ul></>}
    {report.affected_count > 0 && <><p>Будут удалены значения атрибутов в {report.affected_count} записях.</p>
      <div className="type-table-wrap"><table className="type-table"><thead><tr><th>Объект</th><th>Атрибут</th><th>Текущее значение</th></tr></thead><tbody>
        {report.removals.flatMap(item => item.values.map(({ field, value }, index) => <tr key={`${item.id}:${index}`}><td>{item.name ?? item.id}</td><td>{field}</td><td><code>{JSON.stringify(value)}</code></td></tr>))}
      </tbody></table></div></>}
  </section>;
}

function RelationSettings({ draft, onChange, ciTypes, readOnly }: { draft: Draft; onChange: (draft: Draft) => void; ciTypes: CIType[]; readOnly: boolean }) {
  const fixed = ["member_of", "network_flow"].includes(draft.code);
  function pairChange(index: number, field: keyof Pair, value: string) {
    onChange({ ...draft, allowed_pairs: draft.allowed_pairs.map((pair, i) => i === index ? { ...pair, [field]: value } : pair) });
  }
  return <>
    <fieldset className="type-field" disabled={readOnly}>
      <legend>Допустимые пары типов CI</legend>
      {!draft.allowed_pairs.length && <p className="type-note">Все пары типов разрешены.</p>}
      {draft.allowed_pairs.map((pair, index) => <div className="type-grid" key={index}>
        {(["source", "target"] as const).map(field => <label key={field}>{field === "source" ? "Источник" : "Цель"} {index + 1}<select disabled={fixed} value={pair[field]} onChange={e => pairChange(index, field, e.target.value)}>
          {pair[field] === "*" && <option value="*">Любой тип</option>}
          {ciTypes.map(type => <option key={type.id} value={type.code}>{type.name} ({type.code})</option>)}
        </select></label>)}
        {!fixed && !readOnly && <button type="button" className="type-danger" onClick={() => onChange({ ...draft, allowed_pairs: draft.allowed_pairs.filter((_, i) => i !== index) })}>Удалить пару {index + 1}</button>}
      </div>)}
      {!fixed && !readOnly && <button type="button" disabled={!ciTypes.length} onClick={() => onChange({ ...draft, allowed_pairs: [...draft.allowed_pairs, { source: ciTypes[0].code, target: ciTypes[0].code }] })}>Добавить пару</button>}
    </fieldset>
    {draft.code !== "member_of" && <p className="type-note">Выбранные ключевые атрибуты обязательны и участвуют в проверке дублей. {draft.code === "network_flow" ? "Ключи выбираются в полях сетевого правила. Связь между парой ВМ остаётся единственной; для ICMP и ANY порт не задаётся." : "Пустой набор означает уникальность по типу и направленной паре CI."}</p>}
  </>;
}

export default function TypesPage() {
  const admin = useRole() === "admin";
  const client = useQueryClient();
  const [kind, setKind] = useState<Kind>("ci");
  const [current, setCurrent] = useState<BaseType | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const ciTypes = useQuery({ queryKey: ["ci-types"], queryFn: ({ signal }) => api<CIType[]>(endpoints.ci, { signal }) });
  const relationTypes = useQuery({ queryKey: ["relation-types"], queryFn: ({ signal }) => api<RelationType[]>(endpoints.relation, { signal }) });
  const query = kind === "ci" ? ciTypes : relationTypes;
  function reset(type?: CIType | RelationType) {
    setCurrent(type ?? null);
    setDraft(type ? { ...emptyDraft, ...type } : null);
    setReport(null); setConfirmed(false); setError(""); setMessage(""); setDeleting(false);
  }
  function update(next: Draft) {
    setDraft(next); setReport(null); setConfirmed(false); setError(""); setMessage(""); setDeleting(false);
  }
  function begin() { reset(); setDraft({ ...emptyDraft }); }
  async function execute(action: "preview" | "apply" | "delete") {
    if (!draft || !admin || busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const path = endpoints[kind] + (current ? `/${current.id}` : "");
      if (action === "preview") {
        const result = await api<Report>(`${path}/preview`, { method: "POST", body: JSON.stringify(payload(draft, kind, false)) });
        setReport(result); setConfirmed(false);
      } else if (action === "delete") {
        await api<void>(path, { method: "DELETE" });
        reset(); setMessage("Тип удалён.");
      } else {
        const params = new URLSearchParams();
        if (report?.confirmation_token && report.affected_count && confirmed) {
          params.set("confirmation_token", report.confirmation_token);
          params.set("confirm_removed_count", String(report.affected_count));
        }
        await api<CIType | RelationType>(`${path}${params.size ? `?${params}` : ""}`, { method: current ? "PATCH" : "POST", body: JSON.stringify(payload(draft, kind, !current)) });
        reset(); setMessage("Изменения сохранены.");
      }
      if (action !== "preview") await client.invalidateQueries({ queryKey: [kind === "ci" ? "ci-types" : "relation-types"] });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && err.detail && typeof err.detail === "object" && "compatible" in err.detail) {
        setReport(err.detail as Report); setConfirmed(false);
        setError("Данные изменились после проверки. Проверьте отчёт ещё раз.");
      } else setError(errorMessage(err));
    } finally { setBusy(false); }
  }
  const valid = !!draft?.name.trim() && (!!current || /^[a-z][a-z0-9_]{1,63}$/.test(draft.code)) && (kind === "ci" || !!draft.reverse_name.trim());
  const canSave = valid && (!current || (!!report?.compatible && (!report.affected_count || confirmed && !!report.confirmation_token)));
  return <main className="is-page type-page">
    <div className="type-heading">
      <div><h1>Типы CI и связей</h1><p className="is-intro">Настройки модели</p></div>
      {admin && <button type="button" className="type-primary" disabled={busy} onClick={begin}>Создать тип</button>}
    </div>
    {!admin && <p>Доступен просмотр. Для изменения требуется роль администратора.</p>}
    {message && <p role="status" className="type-success">{message}</p>}
    <section className="is-card type-panel">
      <div className="type-tabs" role="group" aria-label="Категория типов">
        <button type="button" disabled={busy} aria-pressed={kind === "ci"} onClick={() => { setKind("ci"); reset(); }}>Типы CI</button>
        <button type="button" disabled={busy} aria-pressed={kind === "relation"} onClick={() => { setKind("relation"); reset(); }}>Типы связей</button>
      </div>
      {query.isPending ? <p role="status">Загрузка типов…</p> : query.isError ? <p role="alert">Не удалось загрузить типы. <button onClick={() => query.refetch()}>Повторить</button></p> :
        !query.data.length ? <p>Типы отсутствуют.</p> : <div className="type-table-wrap"><table className="type-table type-registry" aria-label={kind === "ci" ? "Типы CI" : "Типы связей"}>
          <thead><tr><th>Код</th><th>Наименование</th><th>{kind === "ci" ? "Атрибуты" : "Допустимые пары"}</th><th>Действия</th></tr></thead>
          <tbody>{query.data.map(type => <tr key={type.id}>
            <td><code>{type.code}</code></td><td>{type.name}{type.is_system && <small className="type-system">Встроенный</small>}</td>
            <td>{kind === "ci" ? Object.entries(type.attribute_schema.properties ?? {}).map(([code, schema]) => typeof schema === "object" ? schema.title || code : code).join(", ") || "—" :
              "allowed_pairs" in type && type.allowed_pairs.length ? type.allowed_pairs.map(pair => `${ciTypes.data?.find(item => item.code === pair.source)?.name ?? pair.source} → ${ciTypes.data?.find(item => item.code === pair.target)?.name ?? pair.target}`).join(", ") : "Все пары"}</td>
            <td><button type="button" disabled={busy} aria-label={`${admin ? "Редактировать" : "Просмотр"} ${type.name}`} onClick={() => reset(type)}>{admin ? "Редактировать" : "Просмотр"}</button></td>
          </tr>)}</tbody>
        </table></div>}
    </section>
    <Modal opened={!!draft} onClose={() => { if (!busy) reset(); }} title={kind === "ci" ? "Редактор типа CI" : "Редактор типа связи"} size={760} radius="lg" centered closeOnClickOutside={false} closeOnEscape={!busy} withCloseButton={!busy} classNames={{ content: "type-dialog", header: "type-dialog-header", title: "type-dialog-title", overlay: "type-dialog-overlay" }}>
      {draft && <div className="type-page type-dialog-body">
        <fieldset disabled={busy} className="type-form">
          <div className="type-grid">
            <label>Код типа<input disabled={!admin} value={draft.code} readOnly={!!current} required pattern="[a-z][a-z0-9_]{1,63}" onChange={e => update({ ...draft, code: e.target.value })} /></label>
            <label>Название типа<input disabled={!admin} required value={draft.name} onChange={e => update({ ...draft, name: e.target.value })} /></label>
            {kind === "ci" ? <><label>Описание<input disabled={!admin} value={draft.description ?? ""} onChange={e => update({ ...draft, description: e.target.value || null })} /></label><label>Иконка<input disabled={!admin} value={draft.icon ?? ""} onChange={e => update({ ...draft, icon: e.target.value || null })} /></label></> :
              <><label>Обратное название<input disabled={!admin} required value={draft.reverse_name} onChange={e => update({ ...draft, reverse_name: e.target.value })} /></label><label className="type-check"><input disabled={!admin} type="checkbox" checked={draft.propagates_impact} onChange={e => update({ ...draft, propagates_impact: e.target.checked })} />Распространяет влияние</label></>}
          </div>
          {kind === "relation" && <RelationSettings draft={draft} onChange={update} ciTypes={ciTypes.data ?? []} readOnly={!admin || busy} />}
          <h3>Атрибуты</h3><TypeSchemaEditor key={`${kind}:${current?.id ?? "new"}`} schema={draft.attribute_schema} onChange={(attribute_schema, keys) => update({ ...draft, attribute_schema, key_attributes: keys ?? draft.key_attributes })} disabled={!admin || busy}
            keyAttributes={kind === "relation" && !["network_flow", "member_of"].includes(draft.code) ? draft.key_attributes : undefined}
            networkRuleKeys={draft.code === "network_flow" ? draft.key_attributes : undefined}
            footerAction={admin && current ? <button type="button" className="type-primary" disabled={!valid || busy} onClick={() => execute("preview")}>Проверить совместимость</button> : undefined} />
        </fieldset>
        {report && <ChangeReport report={report} />}
        {error && <p role="alert" className="type-error">{error}</p>}
        {admin && report?.compatible && report.affected_count > 0 && <label className="type-check type-confirm"><input type="checkbox" checked={confirmed} disabled={busy} onChange={e => setConfirmed(e.target.checked)} />Подтверждаю удаление значений в {report.affected_count} записях</label>}
        <div className="type-actions type-modal-actions">
          <button type="button" disabled={busy} onClick={() => reset()}>{admin ? "Отмена" : "Закрыть"}</button>
          {admin && <div className="type-actions type-footer-actions">
            {current && !current.is_system && <button type="button" className="type-danger" disabled={busy} onClick={() => setDeleting(true)}>Удалить тип</button>}
            <button type="button" className="type-primary" disabled={!canSave || busy} onClick={() => execute("apply")}>{current ? "Применить изменения" : "Создать"}</button>
          </div>}
        </div>
        {admin && current?.is_system && <small className="type-note">Встроенный тип удалить нельзя.</small>}
        {deleting && <section className="type-report"><p>Удалить тип «{current?.name}»? Используемые типы удалить невозможно.</p><div className="type-actions"><button type="button" className="type-danger" disabled={busy} onClick={() => execute("delete")}>Подтвердить удаление</button><button type="button" disabled={busy} onClick={() => setDeleting(false)}>Отмена удаления</button></div></section>}
        {busy && <p role="status">Выполняется операция…</p>}
      </div>}
    </Modal>
  </main>;
}
