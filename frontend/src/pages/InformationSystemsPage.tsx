import { Button, Checkbox, Loader, Modal, MultiSelect, TextInput, Group } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useAuth } from "react-oidc-context";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useRole } from "../auth/roles";
import InformationSystemForm, { type SystemType } from "../components/InformationSystemForm";

const kinds = { business: "Прикладная", infrastructure: "Служебная" };
const criticalities = {
  mission_critical: "Миссионно-критичная",
  business_critical: "Бизнес-критичная",
  business_operational: "Бизнес-операционная",
  office: "Офисная",
};
const statuses = {
  planned: "Запланирована", active: "Активная", maintenance: "Обслуживание",
  decommissioned: "Выведена из эксплуатации",
};

type System = {
  id: string;
  code: string;
  name: string;
  kind: keyof typeof kinds;
  criticality: keyof typeof criticalities;
  status: keyof typeof statuses;
  ci_count: number;
};
type Registry = { items: System[]; total: number; registry_total: number; limit: number; offset: number };
type SortField = Exclude<keyof System, "id">;
const columns: { field: SortField; label: string }[] = [
  { field: "code", label: "Код" }, { field: "name", label: "Наименование" },
  { field: "kind", label: "Вид ИС" }, { field: "criticality", label: "Критичность" },
  { field: "ci_count", label: "Количество CI" }, { field: "status", label: "Статус" },
];
const options = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }));

export default function InformationSystemsPage() {
  const auth = useAuth();
  const role = useRole();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const types = useQuery({ queryKey: ["ci-types", auth.user?.profile.sub], queryFn: ({ signal }) => api<SystemType[]>("/ci-types", { signal }), enabled: creating && role === "admin", retry: false });
  const systemType = types.data?.find(type => type.code === "information_system");
  const [search, setSearch] = useState("");
  const [kind, setKind] = useState<string[]>([]);
  const [criticality, setCriticality] = useState<string[]>([]);
  const [status, setStatus] = useState<string[]>([]);
  const [editable, setEditable] = useState(false);
  const [sort, setSort] = useState<{ field: SortField; direction: "asc" | "desc" }>({ field: "name", direction: "asc" });
  const [limit, setLimit] = useState(50);
  const [offset, setOffset] = useState(0);

  // FR-2: поиск, фильтрация и сортировка выполняются над всей серверной выборкой.
  const params = new URLSearchParams({ sort_by: sort.field, sort_direction: sort.direction, limit: String(limit), offset: String(offset), editable_only: String(editable) });
  if (search.trim()) params.set("q", search.trim());
  for (const [key, values] of Object.entries({ kind, criticality, status })) {
    values.forEach(value => params.append(key, value));
  }
  const query = useQuery({
    queryKey: ["information-systems", auth.user?.profile.sub, params.toString()],
    queryFn: ({ signal }) => api<Registry>(`/information-systems?${params}`, { signal }),
    retry: false,
  });
  const data = query.data;

  function reset() {
    setSearch(""); setKind([]); setCriticality([]); setStatus([]); setEditable(false); setOffset(0);
  }

  function changeSort(field: SortField) {
    setSort(current => ({ field, direction: current.field === field && current.direction === "asc" ? "desc" : "asc" }));
    setOffset(0);
  }

  return (
    <div className="is-page">
      <Group justify="space-between"><h1>Информационные системы</h1>{role === "admin" && <Button color="#395e66" onClick={() => setCreating(true)}>Создать ИС</Button>}</Group>
      <Modal opened={creating && role === "admin"} onClose={() => setCreating(false)} title="Создание ИС" size="lg" closeOnClickOutside={false}>
        {types.isPending ? <Loader /> : types.isError || !systemType ? <p role="alert">Не удалось загрузить тип ИС. <Button onClick={() => types.refetch()}>Повторить</Button></p> : <InformationSystemForm type={systemType} onCancel={() => setCreating(false)} onSaved={system => { setCreating(false); void client.invalidateQueries(); navigate(`/information-systems/${system.id}`); }} />}
      </Modal>
      <p className="is-intro">Реестр прикладных и служебных информационных систем</p>
      <section className="is-card" aria-label="Реестр информационных систем">
        <div className="is-filters">
          <TextInput type="search" label="Поиск ИС" placeholder="Наименование или код" value={search} onChange={event => { setSearch(event.currentTarget.value); setOffset(0); }} size="md" />
          <MultiSelect label="Вид ИС" placeholder={kind.length ? undefined : "Все виды"} data={options(kinds)} value={kind} onChange={values => { setKind(values); setOffset(0); }} clearable size="md" />
          <MultiSelect label="Критичность" placeholder={criticality.length ? undefined : "Все уровни"} data={options(criticalities)} value={criticality} onChange={values => { setCriticality(values); setOffset(0); }} clearable size="md" />
          <MultiSelect label="Статус" placeholder={status.length ? undefined : "Все статусы"} data={options(statuses)} value={status} onChange={values => { setStatus(values); setOffset(0); }} clearable size="md" />
          <Button variant="outline" className="is-button" onClick={reset} size="md">Сбросить</Button>
          <Checkbox className="is-own" label="Только ИС, доступные мне для редактирования" checked={editable} onChange={event => { setEditable(event.currentTarget.checked); setOffset(0); }} />
        </div>
        {query.isPending || query.isFetching ? (
          <div role="status" className="is-message"><Loader size="sm" color="#395e66" /> Загрузка реестра ИС…</div>
        ) : query.isError ? (
          <div className="is-message" role="alert">Не удалось загрузить реестр ИС. <Button onClick={() => query.refetch()} className="is-button" variant="outline">Повторить</Button></div>
        ) : data && <>
          <div className="is-list-head" role="status">Найдено ИС: {data.total} из {data.registry_total}</div>
          {data.items.length ? (
            <div className="is-table-wrap" tabIndex={0} aria-label="Таблица реестра ИС">
              <table className="is-table">
                <thead><tr>{columns.map(({ field, label }) => (
                  <th key={field} scope="col" aria-sort={sort.field === field ? sort.direction === "asc" ? "ascending" : "descending" : "none"}>
                    <button onClick={() => changeSort(field)}>{label}{sort.field === field && <span aria-hidden="true"> {sort.direction === "asc" ? "↑" : "↓"}</span>}</button>
                  </th>
                ))}</tr></thead>
                <tbody>{data.items.map(system => (
                  <tr key={system.id}>
                    <td className="is-code">{system.code}</td>
                    <td><Link to={`/information-systems/${system.id}`}>{system.name}</Link></td>
                    <td>{kinds[system.kind]}</td><td>{criticalities[system.criticality]}</td>
                    <td>{system.ci_count}</td>
                    <td><span className={`is-status is-status-${system.status}`}>{statuses[system.status]}</span></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <p className="is-message">{data.registry_total === 0 ? "В реестре пока нет информационных систем." : "По заданным фильтрам ничего не найдено."}</p>}
          <footer className="is-footer">
            <span>{data.items.length ? `Показано ${data.offset + 1}–${data.offset + data.items.length} из ${data.total}` : "Нет записей"}</span>
            <div className="is-pagination">
              <label>На странице <select value={limit} onChange={event => { setLimit(Number(event.currentTarget.value)); setOffset(0); }}>
                {[25, 50, 100].map(size => <option key={size} value={size}>{size}</option>)}
              </select></label>
              <button aria-label="Предыдущая страница" disabled={offset === 0 || data.total === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>‹</button>
              <span aria-label="Текущая страница">{Math.floor(offset / limit) + 1} / {Math.max(1, Math.ceil(data.total / limit))}</span>
              <button aria-label="Следующая страница" disabled={offset + limit >= data.total} onClick={() => setOffset(offset + limit)}>›</button>
            </div>
          </footer>
        </>}
      </section>
    </div>
  );
}
