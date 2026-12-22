import { Button, Group, Loader, Modal, MultiSelect, Select, Stack, TagsInput, TextInput } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useAuth } from "react-oidc-context";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError, apiBlob } from "../api/client";
import { useRole } from "../auth/roles";
import CIForm, { blankFields, type CI, type CIFields, type CIType, type Page, ciStatuses, displayValue, statusOptions, type SchemaField } from "../components/CIFields";
import "./ci-pages.css";

type System = { id: string; name: string; code: string };
async function loadSystems(editable = false): Promise<System[]> {
  const results: System[] = [];
  for (let offset = 0; ; offset += 100) {
    const page = await api<Page<System>>(`/information-systems?limit=100&offset=${offset}&editable_only=${editable}`);
    results.push(...page.items);
    if (results.length >= page.total || page.items.length === 0) return results;
  }
}
type Filter = { field: string; op: string; value: string; maximum: string; values?: string[] };
const emptyFilter: Filter = {field:"", op:"eq", value:"", maximum:""};
function filterType(schema?: SchemaField): string | undefined {
  if (!Array.isArray(schema?.type)) return schema?.type;
  const types = schema.type.filter(type => type !== "null");
  return types.length === 1 ? types[0] : undefined;
}
function encodeFilter(filter: Filter, schema?: SchemaField) {
  const {field, op, value, maximum} = filter;
  const type = filterType(schema);
  const scalar = (raw: string) => schema?.enum?.find(item => String(item) === raw) ?? (type === "number" || type === "integer" ? Number(raw) : type === "boolean" ? raw === "true" : raw);
  if (op === "is_set" || op === "is_not_set") return { field, op };
  if (op === "range") return {field, op, ...(value ? {minimum: scalar(value)} : {}), ...(maximum ? {maximum: scalar(maximum)} : {})};
  if (op === "in") return {field, op, values: (filter.values ?? []).map(scalar)};
  return {field, op, value: scalar(value)};
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return typeof error.detail === "string" ? error.detail : JSON.stringify(error.detail);
  return error instanceof Error ? error.message : "Не удалось выполнить операцию";
}

export default function CIListPage() {
  const auth = useAuth();
  const role = useRole();
  const [url, setUrl] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const sub = auth.user?.profile.sub;
  const [search, setSearch] = useState(url.get("q") ?? "");
  const [mode, setMode] = useState(url.get("search_mode") ?? "name_description");
  const [types, setTypes] = useState<string[]>(url.getAll("type_id"));
  const [systems, setSystems] = useState<string[]>(url.getAll("is_id"));
  const [statuses, setStatuses] = useState<string[]>(url.getAll("status"));
  const [tags, setTags] = useState<string[]>(url.getAll("tag"));
  const [filters, setFilters] = useState<Filter[]>(() => {
    try {
      const data: unknown = JSON.parse(url.get("ui_filters") ?? "[]");
      return Array.isArray(data) ? data.filter((item):item is Filter => item && typeof item.field==="string" && typeof item.op==="string" && typeof item.value==="string" && typeof item.maximum==="string") : [];
    } catch { return []; }
  });
  const [draft, setDraft] = useState<Filter>(emptyFilter);
  const [sort, setSort] = useState(url.get("sort_by") ?? "name");
  const [direction, setDirection] = useState(url.get("sort_direction") ?? "asc");
  const [deleted, setDeleted] = useState(url.get("deleted") === "true");
  const [offset, setOffset] = useState(Math.max(0, Number(url.get("offset")) || 0));
  const [limit, setLimit] = useState([25,50,100].includes(Number(url.get("limit"))) ? Number(url.get("limit")) : 50);
  const [creating, setCreating] = useState(url.get("create") === "1");
  const [newType, setNewType] = useState<string | null>(null);
  const [newSystem, setNewSystem] = useState<string | null>(url.get("is_id"));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [downloadError, setDownloadError] = useState("");
  const [downloading, setDownloading] = useState<"csv"|"xlsx"|null>(null);
  const typeQuery = useQuery({queryKey:["ci-types", sub], queryFn: () => api<CIType[]>("/ci-types")});
  const systemQuery = useQuery({queryKey:["ci-system-options", sub], queryFn: () => loadSystems()});
  const editableQuery = useQuery({queryKey:["ci-editable-systems", sub], queryFn: () => loadSystems(true), enabled: role !== "viewer"});
  const typeData = typeQuery.data ?? [];
  const properties = Object.assign({}, ...typeData.filter(type => !types.length || types.includes(String(type.id))).map(type => type.attribute_schema.properties ?? {})) as Record<string, SchemaField>;
  const selectedType = typeData.find(type => String(type.id) === newType);
  const draftSchema = properties[draft.field];
  const draftType = filterType(draftSchema);
  const operations = [{value:"eq",label:"Равно"},{value:"is_set",label:"Задано"},{value:"is_not_set",label:"Не задано"}];
  if (draftSchema?.enum) operations.push({value:"in",label:"Из списка"});
  else if (["number","integer"].includes(draftType ?? "") || ["date","date-time"].includes(draftSchema?.format ?? "")) operations.push({value:"range",label:"Диапазон"});
  else if (draftType === "string") operations.push({value:"contains",label:"Содержит"});
  const enumOptions = draftSchema?.enum?.map(item=>({value:String(item),label:displayValue(item)})) ?? [];
  const params = new URLSearchParams({sort_by:sort, sort_direction:direction, limit:String(limit), offset:String(offset), search_mode:mode, deleted:String(deleted)});
  if (search.trim()) params.set("q",search.trim());
  for (const [key, values] of Object.entries({type_id:types, is_id:systems, status:statuses, tag:tags})) values.forEach(value => params.append(key,value));
  if (filters.length) params.set("attribute_filters", JSON.stringify(filters.map(filter => encodeFilter(filter, properties[filter.field]))));
  const backParams = new URLSearchParams(params);
  backParams.delete("attribute_filters");
  const defaults={sort_by:"name",sort_direction:"asc",limit:"50",offset:"0",search_mode:"name_description",deleted:"false"};
  Object.entries(defaults).forEach(([key,value])=>{if(backParams.get(key)===value)backParams.delete(key);});
  if (filters.length) backParams.set("ui_filters",JSON.stringify(filters));
  const back = backParams.size?`/cis?${backParams}`:"/cis";
  if (creating) backParams.set("create","1");
  const address = backParams.toString();
  // Сохраняем параметры при возврате через историю браузера.
  useEffect(()=>{
    if(address!==url.toString())setUrl(address,{replace:true});
  },[address,setUrl,url]);
  const query = useQuery({queryKey:["cis",sub,params.toString()], enabled: !filters.length || !!typeQuery.data, queryFn:({signal}) => api<Page<CI>>(`/cis?${params}`,{signal}), retry:false});
  function change<T>(setter:(value:T)=>void,value:T) { setter(value); setOffset(0); }
  function reset() {
    setSearch("");setMode("name_description");setTypes([]);setSystems([]);setStatuses([]);setTags([]);setFilters([]);setDraft(emptyFilter);setSort("name");setDirection("asc");setDeleted(false);setOffset(0);
  }
  async function create(fields:CIFields) {
    setBusy(true); setProblem("");
    try {
      const ci = await api<CI>("/cis",{method:"POST",body:JSON.stringify({...fields,type_id:Number(newType),is_id:newSystem})});
      await client.invalidateQueries();
      navigate(`/cis/${ci.id}`,{state:{back}});
    } catch (error) { setProblem(errorMessage(error)); } finally {setBusy(false);}
  }
  async function download(format:"csv"|"xlsx") {
    setDownloadError("");setDownloading(format);
    try {
      const exportParams = new URLSearchParams(params);
      exportParams.delete("limit"); exportParams.delete("offset"); exportParams.set("format",format);
      const blob = await apiBlob(`/export/cis?${exportParams}`);
      const href = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href=href; anchor.download=`cis.${format}`; anchor.click(); setTimeout(()=>URL.revokeObjectURL(href),1000);
    } catch (error) { setDownloadError(errorMessage(error)); } finally {setDownloading(null);}
  }
  return <div className="is-page ci-page">
    <Group justify="space-between"><h1>Конфигурационные единицы</h1>{role !== "viewer" && !!editableQuery.data?.length && <Button color="#395e66" onClick={()=>{setCreating(true);setProblem("");setNewSystem(systems.length===1?systems[0]:null);setNewType(null);}}>Создать CI</Button>}</Group>
    <section className="is-card ci-panel">
      <div className="ci-filter-grid">
        <TextInput label="Поиск CI" value={search} error={mode==="ip" && query.error instanceof ApiError && query.error.status===422 ? "Укажите IPv4 или IPv6 адрес" : undefined} onChange={e=>change(setSearch,e.currentTarget.value)} />
        <Select label="Режим поиска" value={mode} data={[{value:"name_description",label:"Имя или описание"},{value:"dns_name",label:"DNS-имя"},{value:"ip",label:"IP-адрес"},{value:"itsm_key",label:"Ключ ITSM"}]} onChange={v=>v&&change(setMode,v)} />
        <MultiSelect label="Тип" data={typeData.map(t=>({value:String(t.id),label:t.name}))} value={types} onChange={v=>{change(setTypes,v);setFilters([]);setDraft(emptyFilter);}} searchable />
        <MultiSelect label="ИС" data={(systemQuery.data??[]).map(s=>({value:s.id,label:s.name}))} value={systems} onChange={v=>change(setSystems,v)} searchable />
        <MultiSelect label="Статус" data={statusOptions} value={statuses} onChange={v=>change(setStatuses,v)} />
        <TagsInput label="Теги" value={tags} onChange={v=>change(setTags,v)} />
        <Select label="Сортировка" value={sort} data={[{value:"name",label:"Наименование"},{value:"type",label:"Тип"},{value:"status",label:"Статус"},{value:"updated_at",label:"Изменение"}]} onChange={v=>v&&change(setSort,v)} />
        <Select label="Порядок" value={direction} data={[{value:"asc",label:"По возрастанию"},{value:"desc",label:"По убыванию"}]} onChange={v=>v&&change(setDirection,v)}/>
        <Select label="Состояние записей" value={deleted?"deleted":"alive"} data={[{value:"alive",label:"Действующие"},{value:"deleted",label:"Удалённые"}]} onChange={v=>change(setDeleted,v==="deleted")}/>
      </div>
      <details><summary>Фильтры атрибутов</summary><div className="ci-filter-grid">
        <Select label="Атрибут" data={Object.keys(properties)} value={draft.field||null} onChange={v=>setDraft({...emptyFilter,field:v??""})} searchable/>
        <Select label="Условие" value={draft.op} data={operations} onChange={v=>v&&setDraft({...draft,op:v,value:"",maximum:"",values:[]})}/>
        {draft.op==="in" ? <MultiSelect label="Значения" data={enumOptions} value={draft.values??[]} onChange={values=>setDraft({...draft,values})}/> :
          !draft.op.startsWith("is_") && (draftSchema?.enum || draftType==="boolean" ?
          <Select label="Значение" value={draft.value||null} data={draftSchema?.enum?enumOptions:[{value:"true",label:"Да"},{value:"false",label:"Нет"}]} onChange={value=>setDraft({...draft,value:value??""})}/> :
          <TextInput type={draftSchema?.format==="date"?"date":["integer","number"].includes(draftType??"")?"number":"text"} label={draft.op==="range"?"От":"Значение"} value={draft.value} onChange={e=>setDraft({...draft,value:e.currentTarget.value})}/>)}
        {draft.op==="range" && <TextInput type={draftSchema?.format==="date"?"date":["integer","number"].includes(draftType??"")?"number":"text"} label="До" value={draft.maximum} onChange={e=>setDraft({...draft,maximum:e.currentTarget.value})}/>}
        <Button color="#395e66" disabled={!draft.field || (!draft.op.startsWith("is_")&&!draft.value&&!draft.maximum&&!draft.values?.length)} onClick={()=>{change(setFilters,[...filters,draft]);setDraft(emptyFilter);}}>Добавить фильтр</Button>
      </div>{filters.map((filter,i)=><Button key={i} variant="light" onClick={()=>change(setFilters,filters.filter((_,index)=>index!==i))}>{filter.field}: {filter.op} {filter.values?.join(", ") || filter.value} {filter.maximum} ×</Button>)}</details>
      <Group mt="md"><Button variant="default" onClick={reset}>Сбросить</Button><Button variant="default" loading={downloading==="csv"} disabled={downloading==="xlsx"} onClick={()=>download("csv")}>Экспорт CSV</Button><Button variant="default" loading={downloading==="xlsx"} disabled={downloading==="csv"} onClick={()=>download("xlsx")}>Экспорт XLSX</Button></Group>
      {downloadError&&<p role="alert">{downloadError}</p>}
      {(typeQuery.isError||systemQuery.isError)&&<p role="alert">Не удалось загрузить справочники фильтров</p>}
    </section>
    <section className="is-card ci-results">
      {query.isPending?<div className="is-message" role="status"><Loader size="sm"/> Загрузка CI…</div>:query.isError?<div className="is-message" role="alert">{errorMessage(query.error)} <Button color="#395e66" onClick={()=>query.refetch()}>Повторить</Button></div>:<>
        <div className="is-list-head">Найдено CI: {query.data.total}</div>
        {query.data.items.length===0?<div className="is-message">Конфигурационные единицы не найдены</div>:<div className="is-table-wrap"><table className="is-table"><thead><tr>{[{key:"name",label:"Наименование"},{key:"type",label:"Тип"},{key:"",label:"ИС"},{key:"status",label:"Статус"},{key:"",label:"Ключ ITSM"},{key:"updated_at",label:"Изменён"}].map(({key,label})=><th key={label} aria-sort={key&&key===sort?(direction==="asc"?"ascending":"descending"):undefined}>{key?<button onClick={()=>{if(sort===key)change(setDirection,direction==="asc"?"desc":"asc");else {change(setSort,key);setDirection("asc");}}}>{label}{sort===key?(direction==="asc"?" ↑":" ↓"):""}</button>:label}</th>)}</tr></thead><tbody>{query.data.items.map(ci=><tr key={ci.id}><td><Link state={{back}} to={typeData.find(t=>t.id===ci.type_id)?.code==="information_system"?`/information-systems/${ci.id}`:`/cis/${ci.id}`}>{ci.name}</Link></td><td>{typeData.find(t=>t.id===ci.type_id)?.name??ci.type_id}</td><td>{ci.is_id?<Link to={`/information-systems/${ci.is_id}`}>{systemQuery.data?.find(s=>s.id===ci.is_id)?.name??ci.is_id}</Link>:"Не задано"}</td><td>{deleted?"Удалён":ciStatuses[ci.status]}</td><td>{ci.itsm_key??"Не задано"}</td><td>{new Date(ci.updated_at).toLocaleString("ru-RU")}</td></tr>)}</tbody></table></div>}
        <div className="is-footer"><span>{query.data.total?offset+1:0}–{Math.min(offset+limit,query.data.total)} из {query.data.total}</span><div className="is-pagination"><label>На странице <select value={limit} onChange={e=>change(setLimit,Number(e.currentTarget.value))}>{[25,50,100].map(n=><option key={n}>{n}</option>)}</select></label><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-limit))} aria-label="Предыдущая страница">‹</button><button disabled={offset+limit>=query.data.total} onClick={()=>setOffset(offset+limit)} aria-label="Следующая страница">›</button></div></div>
      </>}
    </section>
    {role!=="viewer"&&<Modal opened={creating} onClose={()=>{if(!busy)setCreating(false);}} title="Создание CI" size="lg"><Stack>
      <Select label="ИС" required searchable value={newSystem} data={(editableQuery.data??[]).map(s=>({value:s.id,label:s.name}))} onChange={setNewSystem}/>
      <Select label="Тип CI" required value={newType} searchable data={typeData.filter(t=>t.code!=="information_system").map(t=>({value:String(t.id),label:t.name}))} onChange={setNewType}/>
      {editableQuery.isError&&<p role="alert">Не удалось получить доступные ИС</p>}
      {!editableQuery.isPending&&editableQuery.data?.length===0&&<p>Нет ИС, доступных для создания CI.</p>}
      {selectedType&&newSystem&&editableQuery.data?.some(s=>s.id===newSystem)&&<CIForm key={`${selectedType.id}:${newSystem}`} type={selectedType} initial={blankFields} onSave={create} busy={busy} error={problem} submitLabel="Создать CI" onCancel={()=>setCreating(false)}/>}
    </Stack></Modal>}
  </div>;
}
