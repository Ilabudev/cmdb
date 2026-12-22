import { Button, Group, Loader, Modal, Stack, Tabs } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useAuth } from "react-oidc-context";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useCurrentUser } from "../auth/roles";
import AuditTrail from "../components/AuditTrail";
import CIForm, { type CI, type CIFields, type CIType, ciStatuses, displayValue } from "../components/CIFields";
import { errorMessage } from "./CIListPage";
import "./ci-pages.css";

type RestoreResult = { ci: CI; restored_relation_ids: string[]; skipped_relations: { relation_id: string; message: string; reason: string; related_ci_id?: string }[] };
type Editor = { username: string };

function fieldsOf(ci: CI): CIFields {
  const { name, status, itsm_key, owner, description, tags, attributes } = ci;
  return {name, status, itsm_key, owner, description, tags, attributes};
}

const fieldLabels: Record<keyof Omit<CIFields, "attributes">, string> = {
  name:"Наименование", status:"Статус", itsm_key:"Ключ ITSM", owner:"Владелец", description:"Описание", tags:"Теги",
};

type ConflictValue = { key: string; label: string; yours: unknown; current: unknown; apply: (fields: CIFields, value: unknown) => CIFields };

function comparison(yours: CIFields, current: CIFields): ConflictValue[] {
  const changes: ConflictValue[] = [];
  for (const key of Object.keys(fieldLabels) as (keyof typeof fieldLabels)[]) {
    if (JSON.stringify(yours[key]) !== JSON.stringify(current[key])) {
      changes.push({key,label:fieldLabels[key],yours:yours[key],current:current[key],apply:(fields,value)=>({...fields,[key]:value})});
    }
  }
  for (const key of new Set([...Object.keys(yours.attributes),...Object.keys(current.attributes)])) {
    if (JSON.stringify(yours.attributes[key]) !== JSON.stringify(current.attributes[key])) {
      changes.push({key:"attribute:"+key,label:key,yours:yours.attributes[key],current:current.attributes[key],apply:(fields,value)=>{
        const attributes = {...fields.attributes};
        if (value===undefined) delete attributes[key]; else attributes[key]=value;
        return {...fields,attributes};
      }});
    }
  }
  return changes;
}

async function loadCI(id:string, signal?:AbortSignal):Promise<CI> {
  try { return await api<CI>(`/cis/${id}`,{signal}); }
  catch(error) {
    if (!(error instanceof ApiError) || error.status!==404) throw error;
    return api<CI>(`/cis/${id}/deleted`,{signal});
  }
}

export default function CIDetailPage() {
  const {id = ""} = useParams();
  const state=useLocation().state as {back?:string;systemBack?:string}|null;
  const back=state?.systemBack?.startsWith("/information-systems/")?state.systemBack:(state?.back==="/cis" || state?.back?.startsWith("/cis?"))?state.back:"/cis";
  const backLabel=back.startsWith("/information-systems/")?"← Состав ИС":"← Конфигурационные единицы";
  const auth = useAuth();
  const sub = auth.user?.profile.sub;
  const currentUser=useCurrentUser().data;
  const client=useQueryClient();
  const [tab,setTab]=useState<string|null>("details");
  const [edit,setEdit]=useState<{base:CI; initial:CIFields; restore:boolean; revision:number}|null>(null);
  const [deleting,setDeleting]=useState(false);
  const [busy,setBusy]=useState(false);
  const [problem,setProblem]=useState("");
  const [conflict,setConflict]=useState<{current:CI; yours:CIFields}|null>(null);
  const [chosen,setChosen]=useState<Record<string,boolean>>({});
  const [result,setResult]=useState<RestoreResult|null>(null);
  const query=useQuery({queryKey:["ci-detail",sub,id],queryFn:({signal})=>loadCI(id,signal),retry:false});
  const ci=query.data;
  const typeQuery=useQuery({queryKey:["ci-type",sub,ci?.type_id],queryFn:({signal})=>api<CIType>(`/ci-types/${ci?.type_id}`,{signal}),enabled:!!ci});
  const type=typeQuery.data;
  const systemQuery=useQuery({queryKey:["ci-system",sub,ci?.is_id],queryFn:({signal})=>api<CI>(`/cis/${ci?.is_id}`,{signal}),enabled:!!ci?.is_id,retry:false});
  const editorQuery=useQuery({queryKey:["is-editors",sub,ci?.is_id],queryFn:({signal})=>api<Editor[]>(`/cis/${ci?.is_id}/editors`,{signal}),enabled:!!ci?.is_id&&currentUser?.role==="editor",retry:false});
  const writable=currentUser?.role==="admin" || (currentUser?.role==="editor" && type?.code!=="information_system" && editorQuery.data?.some(editor=>editor.username===currentUser.username));
  const deleted=!!ci?.deleted_at;

  function startEditing(restore:boolean) {
    if (!ci) return;
    setProblem(""); setConflict(null); setResult(null); setEdit({base:ci,initial:fieldsOf(ci),restore,revision:0});
  }
  async function save(fields:CIFields) {
    if(!edit) return;
    setBusy(true);setProblem("");setConflict(null);
    try {
      const body=JSON.stringify({...fields,updated_at:edit.base.updated_at});
      if(edit.restore) {
        const restored=await api<RestoreResult>(`/cis/${id}/restore`,{method:"POST",body});
        setResult(restored);
        client.setQueryData(["ci-detail",sub,id],restored.ci);
      } else {
        const updated=await api<CI>(`/cis/${id}`,{method:"PATCH",body});
        client.setQueryData(["ci-detail",sub,id],updated);
      }
      setEdit(null);
      await client.invalidateQueries();
    } catch(error) {
      if(error instanceof ApiError && error.status===409 && typeof error.detail==="object" && error.detail!==null) {
        const detail=error.detail as {code?:string; current?:CI; message?:string};
        if(detail.code==="ci_conflict" && detail.current) {
          setConflict({current:detail.current,yours:fields});
          const original=fieldsOf(edit.base);
          setChosen(Object.fromEntries(comparison(fields,fieldsOf(detail.current)).map(item=>[
            item.key, item.key.startsWith("attribute:")
              ? JSON.stringify(item.yours)!==JSON.stringify(original.attributes[item.key.slice(10)])
              : JSON.stringify(item.yours)!==JSON.stringify(original[item.key as keyof CIFields])
          ])));
        } else setProblem(detail.code==="ci_deleted" ? "CI удалён. Введённые значения доступны для копирования." : errorMessage(error));
      } else setProblem(errorMessage(error));
    } finally {setBusy(false);}
  }
  function acceptComparison() {
    if(!conflict || !edit) return;
    const merged=comparison(conflict.yours,fieldsOf(conflict.current)).reduce((fields,item)=>item.apply(fields,chosen[item.key]===false?item.current:item.yours),conflict.yours);
    setEdit({...edit,base:conflict.current,initial:merged,revision:edit.revision+1});
    setConflict(null);
  }
  async function remove() {
    setBusy(true);setProblem("");
    try {
      await api<void>(`/cis/${id}`,{method:"DELETE"});
      await client.invalidateQueries();
      setDeleting(false);
    } catch(error) {setProblem(errorMessage(error));} finally {setBusy(false);}
  }
  if(query.isPending || (!!ci && typeQuery.isPending)) return <div className="is-page"><div className="is-message" role="status"><Loader size="sm"/> Загрузка карточки CI…</div></div>;
  if(query.isError || typeQuery.isError || !ci || !type) return <div className="is-page"><Link to={back}>{backLabel}</Link><div role="alert" className="is-message">Не удалось загрузить карточку CI. <Button color="#395e66" onClick={()=>{query.refetch();if(ci)typeQuery.refetch();}}>Повторить</Button></div></div>;
  if(type.code==="information_system") return <Navigate to={`/information-systems/${id}`} replace state={state}/>;
  const commonValues: [string,React.ReactNode][] = [
    ["Тип",type.name],["Статус",ciStatuses[ci.status]],["Ключ ITSM",ci.itsm_key??"Не задано"],
    ["Информационная система",ci.is_id?<Link to={`/information-systems/${ci.is_id}`}>{systemQuery.data?.name??ci.is_id}</Link>:"Не задано"],
    ["Владелец",ci.owner??"Не задано"],["Описание",ci.description??"Не задано"],["Теги",ci.tags.join(", ")||"Не задано"],
    ["Создан",`${new Date(ci.created_at).toLocaleString("ru-RU")} · ${ci.created_by}`],
    ["Изменён",`${new Date(ci.updated_at).toLocaleString("ru-RU")} · ${ci.updated_by}`],
  ];
  return <div className="is-page ci-page">
    <Link className="is-back" to={back}>{backLabel}</Link>
    <Group justify="space-between" align="flex-start">
      <div><h1>{ci.name}</h1><p>{type.name} · {deleted?"Удалён":ciStatuses[ci.status]}</p></div>
      {writable&&<Group>{deleted?<Button color="#395e66" onClick={()=>startEditing(true)}>Восстановить</Button>:<>
        <Button color="#395e66" onClick={()=>startEditing(false)}>Редактировать</Button><Button color="red" variant="outline" onClick={()=>{setProblem("");setDeleting(true);}}>Удалить CI</Button>
      </>}</Group>}
    </Group>
    {result&&<section className="is-card ci-panel" role="status"><h2>CI восстановлен</h2><p>Восстановлено связей: {result.restored_relation_ids.length}. Пропущено: {result.skipped_relations.length}.</p>
      {result.skipped_relations.length>0&&<ul>{result.skipped_relations.map(item=><li key={item.relation_id}>{item.message} ({item.relation_id})</li>)}</ul>}
    </section>}
    <div className="is-card ci-results"><Tabs value={tab} onChange={setTab} keepMounted={false} color="#395e66">
      <Tabs.List><Tabs.Tab value="details">Сведения</Tabs.Tab><Tabs.Tab value="history">История</Tabs.Tab></Tabs.List>
      <Tabs.Panel value="details" className="ci-panel">
        <dl className="ci-values">{commonValues.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        <h2>Атрибуты</h2>
        {Object.keys(type.attribute_schema.properties??{}).length===0?<p>Атрибуты типа не настроены</p>:<dl className="ci-values">{Object.entries(type.attribute_schema.properties??{}).map(([field,schema])=><div key={field}><dt>{schema.title||field}</dt><dd>{displayValue(ci.attributes[field])}</dd></div>)}</dl>}
      </Tabs.Panel>
      <Tabs.Panel value="history" className="ci-panel"><AuditTrail ciId={id}/></Tabs.Panel>
    </Tabs></div>
    <Modal opened={!!edit} onClose={()=>{if(!busy){setEdit(null);setConflict(null);}}} title={edit?.restore?"Восстановление CI":"Редактирование CI"} size="lg">
      {edit&&<Stack>
        {conflict&&<section role="alert" aria-label="Конфликт изменений"><h3>Запись изменена другим пользователем</h3><p>Сравните значения, выберите итоговые и повторите сохранение.</p>
          {comparison(conflict.yours,fieldsOf(conflict.current)).map(item=><fieldset key={item.key} className="ci-conflict"><legend>{item.label}</legend><label><input type="radio" name={item.key} checked={chosen[item.key]!==false} onChange={()=>setChosen({...chosen,[item.key]:true})}/> Мой ввод: {displayValue(item.yours)}</label><label><input type="radio" name={item.key} checked={chosen[item.key]===false} onChange={()=>setChosen({...chosen,[item.key]:false})}/> Актуальное: {displayValue(item.current)}</label></fieldset>)}
          <Button color="#395e66" onClick={acceptComparison}>Применить выбор</Button>
        </section>}
        {!conflict&&<CIForm key={edit.revision} type={type} initial={edit.initial} onSave={save} busy={busy} error={problem} submitLabel={edit.restore?"Восстановить":"Сохранить"} onCancel={()=>setEdit(null)}/>}
      </Stack>}
    </Modal>
    <Modal opened={deleting} onClose={()=>{if(!busy)setDeleting(false);}} title="Удаление CI"><Stack>
      <p>Удалить «{ci.name}»? CI и его связи будут помечены удалёнными. Запись можно восстановить.</p>
      {problem&&<p role="alert">{problem}</p>}
      <Group justify="flex-end"><Button variant="default" disabled={busy} onClick={()=>setDeleting(false)}>Отмена</Button><Button color="red" loading={busy} onClick={remove}>Удалить CI</Button></Group>
    </Stack></Modal>
  </div>;
}
