import { Alert, Button, Group, Loader, Modal, Tabs } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useAuth } from "react-oidc-context";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { useCurrentUser } from "../auth/roles";
import AuditTrail from "../components/AuditTrail";
import InformationSystemComposition from "../components/InformationSystemComposition";
import InformationSystemEditors, { type Editor } from "../components/InformationSystemEditors";
import InformationSystemForm, { criticalities, errorText, kinds, statuses, type SystemCI, type SystemType } from "../components/InformationSystemForm";

const labels: Record<string, string> = { code: "Код ИС", kind: "Вид ИС", criticality: "Критичность", business_owner: "Бизнес-владелец", support_group: "Группа поддержки", sla: "SLA", personal_data: "Обработка персональных данных" };
const labelValue = (values: Record<string, string>, value: unknown) => values[String(value)] || String(value ?? "—");
const display = (value: unknown) => value == null || value === "" ? "—" : typeof value === "boolean" ? value ? "Да" : "Нет" : typeof value === "object" ? JSON.stringify(value) : String(value);

function SystemDetails({ system, type }: { system: SystemCI; type: SystemType }) {
  const fields: Record<string, unknown> = { "Наименование": system.name, "Статус": labelValue(statuses, system.status), "Владелец": system.owner, "Ключ ITSM": system.itsm_key, "Описание": system.description, "Теги": system.tags?.join(", ") };
  const schema = type.attribute_schema?.properties ?? {};
  for (const name of new Set([...Object.keys(labels), ...Object.keys(schema), ...Object.keys(system.attributes)])) {
    const value = system.attributes[name];
    fields[labels[name] ?? schema[name]?.title ?? name] = name === "kind" ? labelValue(kinds, value) : name === "criticality" ? labelValue(criticalities, value) : value;
  }
  return <><h2>Сведения об ИС</h2><dl className="is-detail-fields">{Object.entries(fields).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl></>;
}

export default function InformationSystemDetailPage() {
  const { id = "" } = useParams();
  const navigationState = useLocation().state as {back?: string} | null;
  const back = navigationState?.back?.startsWith("/cis?") || navigationState?.back === "/cis" ? navigationState.back : "/information-systems";
  const auth = useAuth();
  const { data: user } = useCurrentUser();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "composition";
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const isAdmin = user?.role === "admin";
  const query = useQuery({
    queryKey: ["information-system", auth.user?.profile.sub, id],
    queryFn: async ({ signal }) => {
      const encoded = encodeURIComponent(id);
      let ci: SystemCI;
      try { ci = await api<SystemCI>(`/cis/${encoded}`, { signal }); }
      catch (err) { if (!(err instanceof ApiError) || err.status !== 404) throw err; ci = await api<SystemCI>(`/cis/${encoded}/deleted`, { signal }); }
      const type = await api<SystemType>(`/ci-types/${ci.type_id}`, { signal });
      if (type.code !== "information_system" || ci.id !== id || typeof ci.attributes.code !== "string") throw new Error("Объект не является информационной системой");
      return { ci, type };
    }, retry: false,
  });
  const system = query.data?.ci;
  const editors = useQuery({ queryKey: ["is-editors", auth.user?.profile.sub, id], queryFn: ({ signal }) => api<Editor[]>(`/cis/${id}/editors`, { signal }), enabled: !!system && !system.deleted_at && (tab === "editors" || user?.role === "editor"), retry: false });
  const canWrite = isAdmin || (user?.role === "editor" && !!editors.data?.some(editor => editor.username === user.username));
  function changeTab(value: string | null) {
    const next = new URLSearchParams(params);
    if (value && value !== "composition") next.set("tab", value); else next.delete("tab");
    setParams(next, { replace: true });
  }
  async function remove() {
    setBusy(true); setError("");
    try { await api(`/cis/${id}`, { method: "DELETE" }); setDeleting(false); await client.invalidateQueries(); }
    catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  function save() { setEditing(false); void client.invalidateQueries(); }

  return <div className="is-page">
    <Link className="is-back" to={back}>{back.startsWith("/cis") ? "← Конфигурационные единицы" : "← Информационные системы"}</Link>
    {query.isPending ? <div role="status" className="is-message"><Loader size="sm" /> Загрузка карточки ИС…</div> : query.isError || !system || !query.data ? <div role="alert" className="is-message">Не удалось загрузить карточку ИС. <Button className="is-button" variant="outline" onClick={() => query.refetch()}>Повторить</Button></div> : <>
      <Group justify="space-between" align="start"><div><h1>{system.name}</h1><Group gap="md"><span className="is-code">{String(system.attributes.code)}</span>{system.deleted_at ? <span>Удалена</span> : <><span>{labelValue(kinds, system.attributes.kind)}</span><span>{labelValue(criticalities, system.attributes.criticality)}</span><span>{labelValue(statuses, system.status)}</span></>}</Group></div>
        {isAdmin && <Group>{system.deleted_at ? <Button color="#395e66" onClick={() => setEditing(true)}>Восстановить</Button> : <><Button color="#395e66" onClick={() => setEditing(true)}>Редактировать</Button><Button color="red" variant="outline" onClick={() => { setError(""); setDeleting(true); }}>Удалить</Button></>}</Group>}
      </Group>
      <section className="is-card is-detail">
        <Tabs value={system.deleted_at && ["composition", "editors"].includes(tab) ? "details" : tab} onChange={changeTab} keepMounted={false} color="#395e66">
          <Tabs.List aria-label="Карточка ИС"><Tabs.Tab value="composition" disabled={!!system.deleted_at}>Состав</Tabs.Tab><Tabs.Tab value="details">Сведения</Tabs.Tab><Tabs.Tab value="history">История</Tabs.Tab><Tabs.Tab value="editors" disabled={!!system.deleted_at}>Права на изменение</Tabs.Tab></Tabs.List>
          <Tabs.Panel value="composition"><InformationSystemComposition id={id} canWrite={!!canWrite} /></Tabs.Panel>
          <Tabs.Panel value="details"><SystemDetails system={system} type={query.data.type} /></Tabs.Panel>
          <Tabs.Panel value="history"><AuditTrail ciId={id} /></Tabs.Panel>
          <Tabs.Panel value="editors"><InformationSystemEditors id={id} editors={editors.data} failed={editors.isError} loading={editors.isPending} retry={() => void editors.refetch()} isAdmin={isAdmin} /></Tabs.Panel>
        </Tabs>
      </section>
      <Modal opened={editing && isAdmin} onClose={() => setEditing(false)} title={system.deleted_at ? "Восстановление ИС" : "Редактирование ИС"} size="lg" closeOnClickOutside={false}>
        <InformationSystemForm key={system.id} system={system} type={query.data.type} onCancel={() => { setEditing(false); void query.refetch(); }} onSaved={save} />
      </Modal>
      <Modal opened={deleting && isAdmin} onClose={() => { if (!busy) setDeleting(false); }} title="Удаление ИС" closeOnClickOutside={false}>
        <p>Удалить ИС «{system.name}»? Удаление возможно только при отсутствии действующих CI.</p>
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group justify="flex-end"><Button variant="default" disabled={busy} onClick={() => setDeleting(false)}>Отмена</Button><Button color="red" loading={busy} onClick={() => void remove()}>Удалить</Button></Group>
      </Modal>
    </>}
  </div>;
}
