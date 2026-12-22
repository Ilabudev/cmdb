import { Button, Group, NumberInput, Select, Stack, TagsInput, Textarea, TextInput } from "@mantine/core";
import { useState } from "react";

export const ciStatuses = { planned: "Запланирован", active: "Активен", maintenance: "Обслуживание", decommissioned: "Выведен из эксплуатации" };
export type CIStatus = keyof typeof ciStatuses;
export type SchemaField = {
  title?: string; description?: string; type?: string | string[]; format?: string; enum?: unknown[];
  minimum?: number; maximum?: number; minLength?: number; maxLength?: number;
  properties?: Record<string, SchemaField>; required?: string[]; items?: SchemaField;
};
export type CIType = { id: number; code: string; name: string; attribute_schema: { properties?: Record<string, SchemaField>; required?: string[] } };
export type CIFields = { name: string; status: CIStatus; itsm_key: string | null; owner: string | null; description: string | null; tags: string[]; attributes: Record<string, unknown> };
export type CI = CIFields & { id: string; type_id: number; is_id: string | null; created_at: string; created_by: string; updated_at: string; updated_by: string; deleted_at?: string };
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };
export const blankFields: CIFields = { name: "", status: "active", itsm_key: null, owner: null, description: null, tags: [], attributes: {} };
export const statusOptions = Object.entries(ciStatuses).map(([value, label]) => ({ value, label }));
export const displayValue = (value: unknown) => value == null ? "Не задано" : typeof value === "boolean" ? (value ? "Да" : "Нет") : typeof value === "object" ? JSON.stringify(value) : String(value);

function withValue(fields: Record<string, unknown>, key: string, value: unknown) {
  const next = { ...fields };
  if (value === undefined) delete next[key];
  else next[key] = value;
  return next;
}

const errorFor = (errors: Record<string, string>, path: string) => errors[path];

function initialValue(schema: SchemaField): unknown {
  if (schema.enum) return schema.enum[0];
  if (schema.type === "null" || (Array.isArray(schema.type) && schema.type.includes("null"))) return null;
  if (schema.type === "boolean") return false;
  if (schema.type === "number" || schema.type === "integer") return schema.minimum ?? 0;
  if (schema.type === "object") return {};
  if (schema.type === "array") return [];
  return "";
}

export function AttributeInput({ field, schema, required, value, onChange, errors = {}, path = field }: {
  field: string; schema: SchemaField; required: boolean; value: unknown; onChange: (value: unknown) => void;
  errors?: Record<string,string>; path?: string;
}) {
  const label = schema.title || field;
  const error = errorFor(errors, path);
  const common = { label, description: schema.description, required, error };
  if (schema.enum) return <Select {...common} clearable={!required} value={value === undefined ? null : JSON.stringify(value)} data={schema.enum.map(item => ({ value: JSON.stringify(item), label: displayValue(item) }))} onChange={item => onChange(item === null ? undefined : JSON.parse(item))} />;
  const types = Array.isArray(schema.type) ? schema.type : [schema.type];
  if (types.includes("null")) {
    const nonNullTypes = types.filter(type => type !== "null");
    const valueType = Array.isArray(value) ? "array" : typeof value;
    const type = nonNullTypes.find(item => item === valueType || (item === "integer" && typeof value === "number" && Number.isInteger(value))) ?? nonNullTypes[0];
    const valueSchema = { ...schema, type };
    return <fieldset className="ci-attribute-group">
      <legend>{label}{required ? " *" : ""}</legend>
      <Stack gap="xs">
        {value === null ? <span>NULL (пустое значение)</span> : type &&
          <AttributeInput field={field} schema={valueSchema} required={required} value={value} onChange={onChange} errors={errors} path={path} />}
        {nonNullTypes.length > 1 && <Select label={`Тип значения: ${label}`} data={nonNullTypes.filter((item): item is string => item !== undefined)} value={type ?? null} onChange={item => item && onChange(initialValue({ ...schema, type: item }))} />}
        <Group>
          {value !== null && <Button type="button" variant="default" onClick={() => onChange(null)}>Задать NULL: {label}</Button>}
          {value === null && type && <Button type="button" variant="default" onClick={() => onChange(initialValue(valueSchema))}>Ввести значение: {label}</Button>}
          {!required && value !== undefined && <Button type="button" variant="subtle" onClick={() => onChange(undefined)}>Очистить {label}</Button>}
        </Group>
        {(value === null || !type) && error && <p role="alert">{error}</p>}
      </Stack>
    </fieldset>;
  }
  if (schema.type === "boolean") return <Select {...common} clearable={!required} value={value === undefined ? null : String(value)} data={[{value:"true", label:"Да"},{value:"false", label:"Нет"}]} onChange={item => onChange(item === null ? undefined : item === "true")} />;
  if (schema.type === "number" || schema.type === "integer") return <NumberInput {...common} min={schema.minimum} max={schema.maximum} allowDecimal={schema.type === "number"} value={typeof value === "number" ? value : ""} onChange={item => onChange(item === "" ? undefined : Number(item))} />;
  if (schema.type === "object") {
    const fields = value && typeof value === "object" && !Array.isArray(value) ? value as Record<string,unknown> : undefined;
    return <fieldset className="ci-attribute-group"><legend>{label}{required?" *":""}</legend>
      {fields === undefined ? <Button type="button" variant="default" onClick={()=>onChange({})}>Задать {label}</Button> : <Stack>
        {Object.entries(schema.properties??{}).map(([key,child])=><AttributeInput key={key} field={key} schema={child} required={schema.required?.includes(key)??false} value={fields[key]} onChange={item=>onChange(withValue(fields,key,item))} errors={errors} path={`${path}.${key}`}/>)}
        {!required&&<Button type="button" variant="subtle" onClick={()=>onChange(undefined)}>Очистить {label}</Button>}
      </Stack>}
      {error&&<p role="alert">{error}</p>}
    </fieldset>;
  }
  if (schema.type === "array") {
    const items = Array.isArray(value) ? value : undefined;
    const child = schema.items??{type:"string"};
    return <fieldset className="ci-attribute-group"><legend>{label}{required?" *":""}</legend><Stack>
      {items?.map((item,index)=><div className="ci-array-item" key={index}><AttributeInput field={`Элемент ${index+1}`} schema={child} required value={item} onChange={next=>onChange(items.map((existing,i)=>i===index?next:existing))} errors={errors} path={`${path}.${index}`}/><Button type="button" variant="subtle" color="red" onClick={()=>onChange(items.filter((_,i)=>i!==index))}>Удалить</Button></div>)}
      <Group><Button type="button" variant="default" onClick={()=>onChange([...(items??[]),initialValue(child)])}>Добавить элемент</Button>{!required&&items!==undefined&&<Button type="button" variant="subtle" onClick={()=>onChange(undefined)}>Очистить {label}</Button>}</Group>
      {error&&<p role="alert">{error}</p>}
    </Stack></fieldset>;
  }
  return <TextInput {...common} minLength={schema.minLength} maxLength={schema.maxLength} type={schema.format === "date" ? "date" : schema.format === "email" ? "email" : "text"} value={typeof value === "string" ? value : ""} onChange={event => onChange(event.currentTarget.value || undefined)} />;
}

function decodeErrors(error?: string): Record<string,unknown> {
  if (!error) return {};
  try {const parsed=JSON.parse(error); return parsed && typeof parsed==="object" && !Array.isArray(parsed)?parsed:{};}
  catch {return {};}
}

export default function CIForm({ type, initial, onSave, busy, error, submitLabel = "Сохранить", onCancel }: {
  type: CIType; initial: CIFields; onSave: (fields: CIFields) => void; busy: boolean;
  error?: string; submitLabel?: string; onCancel?: () => void;
}) {
  const [fields, setFields] = useState(initial);
  const update = <K extends keyof CIFields>(field: K, value: CIFields[K]) => setFields(current => ({ ...current, [field]: value }));
  const errors=decodeErrors(error);
  const attrErrors=(errors.attributes && typeof errors.attributes==="object"?errors.attributes:{}) as Record<string,string>;
  const fieldError=(key:string)=>typeof errors[key]==="string"?String(errors[key]):undefined;
  const properties=type.attribute_schema.properties??{};
  const extraFields=Object.keys(fields.attributes).filter(field=>!Object.hasOwn(properties,field));
  return <form onSubmit={event => { event.preventDefault(); onSave(fields); }}>
    <Stack gap="md">
      <TextInput label={type.code === "vm" ? "DNS-имя" : "Наименование"} required error={fieldError("name")} value={fields.name} onChange={event => update("name", event.currentTarget.value)} />
      <Select label="Статус" required error={fieldError("status")} data={statusOptions} value={fields.status} onChange={value => value && update("status", value as CIStatus)} />
      <TextInput label="Ключ ITSM" error={fieldError("itsm_key")} value={fields.itsm_key ?? ""} onChange={event => update("itsm_key", event.currentTarget.value || null)} />
      <TextInput label="Владелец" error={fieldError("owner")} value={fields.owner ?? ""} onChange={event => update("owner", event.currentTarget.value || null)} />
      <Textarea label="Описание" error={fieldError("description")} value={fields.description ?? ""} onChange={event => update("description", event.currentTarget.value || null)} />
      <TagsInput label="Теги" error={fieldError("tags")} value={fields.tags} onChange={value => update("tags", value)} />
      {Object.entries(properties).map(([field, schema]) => <AttributeInput key={field} field={field} schema={schema} required={type.attribute_schema.required?.includes(field) ?? false} value={fields.attributes[field]} errors={attrErrors} onChange={value => setFields(current => ({
        ...current,attributes:withValue(current.attributes,field,value),
      }))} />)}
      {extraFields.map(field=><Group key={field}><span>{field}: {displayValue(fields.attributes[field])}</span><Button type="button" variant="subtle" color="red" onClick={()=>update("attributes",withValue(fields.attributes,field,undefined))}>Удалить атрибут</Button></Group>)}
      {error && <div role="alert">{Object.keys(errors).length?Object.entries(errors).map(([key,value])=><div key={key}>{typeof value==="string"?value:Object.values(value as Record<string,string>).join("; ")}</div>):error}</div>}
      <Group><Button color="#395e66" type="submit" loading={busy}>{submitLabel}</Button>{onCancel&&<Button variant="default" type="button" disabled={busy} onClick={onCancel}>Отмена</Button>}</Group>
    </Stack>
  </form>;
}
