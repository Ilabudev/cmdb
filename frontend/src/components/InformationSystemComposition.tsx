import { Button, Group, Loader, MultiSelect, TextInput } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAuth } from "react-oidc-context";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { options, statuses, type SystemCI, type SystemType } from "./InformationSystemForm";

type Page = { items: SystemCI[]; total: number; limit: number; offset: number };
const pageSize = 25;
const statusLabel = (status: string) => statuses[status as keyof typeof statuses] ?? status;

function MemberRows({ items, types, systemId }: { items: SystemCI[]; types: SystemType[]; systemId: string }) {
  const location = useLocation();
  return <div className="is-table-wrap" tabIndex={0} aria-label="Список компонентов">
    <table className="is-table"><thead><tr><th>Наименование</th><th>Тип CI</th><th>Статус</th><th>IP</th><th>Владелец</th></tr></thead>
      <tbody>{items.map(ci => <tr key={ci.id}>
        <td><Link to={`/cis/${ci.id}`} state={{ systemId, systemBack: location.pathname + location.search }}>{ci.name}</Link></td>
        <td>{types.find(type => type.id === ci.type_id)?.name ?? ci.type_id}</td><td>{statusLabel(ci.status)}</td>
        <td>{String(ci.attributes.ip ?? "—")}</td><td>{ci.owner || "—"}</td>
      </tr>)}</tbody></table>
  </div>;
}

function MemberGroup({ type, initial, params, systemId }: { type: SystemType; initial: Page; params: string; systemId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [offset, setOffset] = useState(0);
  const auth = useAuth();
  const query = useQuery({ queryKey: ["is-member-group", auth.user?.profile.sub, params, type.id, offset], queryFn: ({ signal }) => api<Page>(`/cis?${params}&type_id=${type.id}&offset=${offset}`, { signal }), enabled: expanded && offset > 0, retry: false });
  const page = offset ? query.data : initial;
  return <section className="is-member-group">
    <button className="is-group-toggle" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? "▾" : "▸"} {type.name} ({initial.total})</button>
    {expanded && <>{query.isError ? <p role="alert">Не удалось загрузить компоненты. <Button onClick={() => query.refetch()}>Повторить</Button></p> : !page ? <Loader size="sm" /> : <>
      <MemberRows items={page.items} types={[type]} systemId={systemId} />
      <Group p="sm"><Button variant="default" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Назад</Button><span>{offset + 1}–{offset + page.items.length} из {page.total}</span><Button variant="default" disabled={offset + pageSize >= page.total} onClick={() => setOffset(offset + pageSize)}>Далее</Button></Group>
    </>}</>}
  </section>;
}

export default function InformationSystemComposition({ id, canWrite }: { id: string; canWrite: boolean }) {
  const [state, setState] = useSearchParams();
  const auth = useAuth();
  const search = state.get("q") ?? "";
  const selectedTypes = state.getAll("type");
  const selectedStatuses = state.getAll("status");
  const table = state.get("view") === "table";
  const offset = Number(state.get("offset") ?? 0) || 0;
  const types = useQuery({ queryKey: ["ci-types", auth.user?.profile.sub], queryFn: ({ signal }) => api<SystemType[]>("/ci-types", { signal }), retry: false });
  const availableTypes = (types.data ?? []).filter(type => type.code !== "information_system");
  const filteredTypes = availableTypes.filter(type => !selectedTypes.length || selectedTypes.includes(String(type.id)));
  const params = new URLSearchParams({ is_id: id, limit: String(pageSize) });
  if (search.trim()) params.set("q", search.trim());
  selectedStatuses.forEach(status => params.append("status", status));
  const groups = useQuery({ queryKey: ["is-member-groups", auth.user?.profile.sub, params.toString(), filteredTypes.map(type => type.id)], queryFn: ({ signal }) => Promise.all(filteredTypes.map(async type => ({ type, page: await api<Page>(`/cis?${params}&type_id=${type.id}`, { signal }) }))), enabled: types.isSuccess && !table, retry: false });
  const tableParams = new URLSearchParams(params);
  selectedTypes.forEach(type => tableParams.append("type_id", type));
  tableParams.set("offset", String(offset));
  const rows = useQuery({ queryKey: ["is-member-table", auth.user?.profile.sub, tableParams.toString()], queryFn: ({ signal }) => api<Page>(`/cis?${tableParams}`, { signal }), enabled: types.isSuccess && table, retry: false });
  function change(key: string, values: string[]) {
    const next = new URLSearchParams(state);
    next.delete(key);
    values.forEach(value => { if (value) next.append(key, value); });
    if (key !== "offset") next.delete("offset");
    setState(next, { replace: true });
  }
  const query = table ? rows : groups;
  return <>
    <Group justify="space-between"><h2>Состав ИС</h2>{canWrite && <Button component={Link} to={`/cis?is_id=${id}&create=1`} color="#395e66">Добавить CI</Button>}</Group>
    <div className="is-composition-filters">
      <TextInput label="Поиск в составе" placeholder="Наименование или описание" value={search} onChange={event => change("q", [event.currentTarget.value])} />
      <MultiSelect label="Тип CI" data={availableTypes.map(type => ({ value: String(type.id), label: type.name }))} value={selectedTypes} onChange={value => change("type", value)} clearable />
      <MultiSelect label="Статус CI" data={options(statuses)} value={selectedStatuses} onChange={value => change("status", value)} clearable />
    </div>
    <Group my="md"><Button variant={table ? "default" : "filled"} color="#395e66" aria-pressed={!table} onClick={() => change("view", [])}>Дерево</Button><Button variant={table ? "filled" : "default"} color="#395e66" aria-pressed={table} onClick={() => change("view", ["table"])}>Таблица</Button></Group>
    {types.isError || query.isError ? <p role="alert">Не удалось загрузить состав. <Button onClick={() => types.isError ? types.refetch() : query.refetch()}>Повторить</Button></p> : types.isPending || query.isPending ? <p role="status"><Loader size="sm" /> Загрузка состава…</p> : table && rows.data ? <>
      <p role="status">Найдено CI: {rows.data.total}</p>
      {rows.data.items.length ? <MemberRows items={rows.data.items} types={availableTypes} systemId={id} /> : <p>В составе нет подходящих CI.</p>}
      <Group my="md"><Button variant="default" disabled={offset === 0} onClick={() => change("offset", [String(Math.max(0, offset - pageSize))])}>Назад</Button><Button variant="default" disabled={offset + pageSize >= rows.data.total} onClick={() => change("offset", [String(offset + pageSize)])}>Далее</Button></Group>
    </> : groups.data && <>
      <p role="status">Найдено CI: {groups.data.reduce((total, group) => total + group.page.total, 0)}</p>
      {groups.data.every(group => group.page.total === 0) ? <p>В составе нет подходящих CI.</p> : groups.data.filter(group => group.page.total).map(group => <MemberGroup key={`${params}-${group.type.id}`} type={group.type} initial={group.page} params={params.toString()} systemId={id} />)}
    </>}
  </>;
}
