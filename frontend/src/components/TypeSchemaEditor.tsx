import { useState, type ReactNode } from "react";
import { Modal } from "@mantine/core";

export type Schema = {
  type?: string | string[];
  properties?: Record<string, Schema | boolean>;
  required?: string[];
  items?: Schema | boolean;
  enum?: unknown[];
  title?: string;
  description?: string;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  format?: string;
  [key: string]: unknown;
};

const TYPES = [
  ["string", "Строка"], ["integer", "Целое число"], ["number", "Число"],
  ["boolean", "Логическое значение"], ["enum", "Перечисление"], ["array", "Массив"],
  ["object", "Объект"],
];

function FieldEditor({ field, value, required, onChange, onRequired, onDelete, disabled, selectedKey, onKey, networkRuleKeys, adding = false, codeControl }: {
  field: string; value: Schema | boolean; required: boolean; disabled: boolean;
  onChange: (value: Schema, keys?: string[]) => void; onRequired: (required: boolean) => void; onDelete?: () => void;
  selectedKey?: boolean; onKey?: (selected: boolean) => void; networkRuleKeys?: string[];
  adding?: boolean;
  codeControl?: ReactNode;
}) {
  const schema = typeof value === "object" ? value : null;
  const kind = schema?.enum ? "enum" : typeof schema?.type === "string" ? schema.type : "custom";
  const enumSupported = schema?.enum?.every(item => typeof item === "string") ?? true;
  function patch(key: string, value: unknown) {
    if (!schema) return;
    const next = { ...schema };
    if (value === undefined) delete next[key];
    else next[key] = value;
    onChange(next);
  }
  function changeType(type: string) {
    if (!schema) return;
    const next = { ...schema };
    // При смене типа убираем настройки прежнего типа, сохраняя прочие ограничения схемы.
    for (const key of ["type", "enum", "minimum", "maximum", "minLength", "maxLength", "format", "items", "properties", "required"]) delete next[key];
    if (type === "enum") next.enum = ["значение"];
    else next.type = type;
    onChange(next);
  }
  const flags = <div className="type-actions"><label className="type-check"><input type="checkbox" checked={required} onChange={e => onRequired(e.target.checked)} />{adding ? "Обязательный атрибут" : `Обязательное поле ${field}`}</label>
    {onKey && <label className="type-check"><input type="checkbox" disabled={value === false} checked={selectedKey} onChange={e => onKey(e.target.checked)} />{adding ? "Ключ уникальности" : `Ключ уникальности ${field}`}</label>}
    {!disabled && onDelete && <button type="button" className="type-danger" aria-label={`Удалить атрибут ${field}`} onClick={onDelete}>Удалить</button>}
  </div>;
  return <fieldset className={adding ? "type-form" : "type-field"} disabled={disabled}>
    {!adding && <legend>{field}</legend>}
    {schema ? <>
      <div className="type-grid">
        {adding && codeControl}
        <label>{adding ? "Название" : `Название поля ${field}`}{adding && <small className="type-note">Обязательно</small>}<input required={adding} value={schema.title ?? ""} onChange={e => patch("title", e.target.value || undefined)} /></label>
        {adding ? <label className="type-description">Описание<textarea rows={2} value={schema.description ?? ""} onChange={e => patch("description", e.target.value || undefined)} /></label> : <label>Описание поля {field}<input value={schema.description ?? ""} onChange={e => patch("description", e.target.value || undefined)} /></label>}
        <label>{adding ? "Тип данных" : `Тип поля ${field}`}<select value={kind} onChange={e => changeType(e.target.value)}>
          {(!TYPES.some(([key]) => key === kind)) && <option value={kind}>Специальная схема ({kind})</option>}
          {TYPES.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
        {adding && flags}
        {adding && <h3 className="type-description">Ограничения</h3>}
        {kind === "enum" && enumSupported && <EnumValues field={field} values={schema.enum as string[]} onChange={values => patch("enum", values)} />}
        {kind === "enum" && !enumSupported && <p>Значения специального списка: {JSON.stringify(schema.enum)}</p>}
        {(["integer", "number"].includes(kind)) && <>
          <label>{adding ? "Минимум" : `Минимум ${field}`}<input type="number" step="any" value={schema.minimum ?? ""} onChange={e => patch("minimum", e.target.value === "" ? undefined : Number(e.target.value))} /></label>
          <label>{adding ? "Максимум" : `Максимум ${field}`}<input type="number" step="any" value={schema.maximum ?? ""} onChange={e => patch("maximum", e.target.value === "" ? undefined : Number(e.target.value))} /></label>
        </>}
        {kind === "string" && <>
          <label>{adding ? "Формат" : `Формат ${field}`}<select value={schema.format ?? ""} onChange={e => patch("format", e.target.value || undefined)}>
            {schema.format && !["date", "date-time", "ipv4", "ipv6", "email", "uri", "uuid"].includes(schema.format) && <option value={schema.format}>{schema.format}</option>}
            <option value="">Текст</option>{["date", "date-time", "ipv4", "ipv6", "email", "uri", "uuid"].map(format => <option key={format}>{format}</option>)}
          </select></label>
          <label>{adding ? "Минимальная длина" : `Минимальная длина ${field}`}<input type="number" min="0" value={schema.minLength ?? ""} onChange={e => patch("minLength", e.target.value === "" ? undefined : Number(e.target.value))} /></label>
          <label>{adding ? "Максимальная длина" : `Максимальная длина ${field}`}<input type="number" min="0" value={schema.maxLength ?? ""} onChange={e => patch("maxLength", e.target.value === "" ? undefined : Number(e.target.value))} /></label>
        </>}
      </div>
      {kind === "object" && <TypeSchemaEditor schema={schema} onChange={onChange} disabled={disabled} />}
      {kind === "array" && typeof schema.items === "object" && schema.items.properties && <TypeSchemaEditor schema={schema.items} onChange={(items, keys) => onChange({ ...schema, items }, keys)} disabled={disabled} keyAttributes={networkRuleKeys} />}
      {kind === "array" && !(typeof schema.items === "object" && schema.items.properties) && <label>Тип элемента массива {field}<select value={typeof schema.items === "object" && typeof schema.items.type === "string" ? schema.items.type : ""} onChange={e => patch("items", e.target.value ? { type: e.target.value } : undefined)}>
        <option value="">Любой</option>{TYPES.filter(([key]) => !["array", "enum", "object"].includes(key)).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
      </select></label>}
      {Object.keys(schema).some(key => !["type", "properties", "required", "items", "enum", "title", "description", "minimum", "maximum", "minLength", "maxLength", "format"].includes(key)) && <p className="type-note">Дополнительные ограничения схемы сохраняются.</p>}
    </> : <p>Специальное ограничение: {value ? "разрешено любое значение" : "значение запрещено"}.</p>}
    {(!adding || !schema) && flags}
  </fieldset>;
}

function EnumValues({ field, values, onChange }: { field: string; values: string[]; onChange: (values: string[]) => void }) {
  return <div className="type-enum"><strong>Допустимые значения {field}</strong>
    {values.map((value, index) => <div key={index} className="type-actions">
      <input aria-label={`Значение ${field} ${index + 1}`} value={value} onChange={e => onChange(values.map((item, i) => i === index ? e.target.value : item))} />
      <button type="button" aria-label={`Удалить значение ${field} ${index + 1}`} disabled={values.length === 1} onClick={() => onChange(values.filter((_, i) => i !== index))}>Удалить</button>
    </div>)}
    <button type="button" onClick={() => onChange([...values, ""])}>Добавить значение</button>
  </div>;
}

// FR-5–7: редактируем схему через поля, копируя существующие расширенные ограничения.
export default function TypeSchemaEditor({ schema, onChange, disabled = false, keyAttributes, networkRuleKeys, footerAction }: { schema: Schema; onChange: (schema: Schema, keys?: string[]) => void; disabled?: boolean; keyAttributes?: string[]; networkRuleKeys?: string[]; footerAction?: ReactNode }) {
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [newSchema, setNewSchema] = useState<Schema | boolean>({ type: "string" });
  const [editing, setEditing] = useState<string | null>(null);
  const [newNetworkKeys, setNewNetworkKeys] = useState<string[] | undefined>();
  const [newRequired, setNewRequired] = useState(false);
  const [newKey, setNewKey] = useState(false);
  const properties = schema.properties ?? {};
  const required = schema.required ?? [];
  const duplicate = Object.hasOwn(properties, name.trim());
  const validCode = /^[a-z][a-z0-9_]*$/.test(name.trim());
  const canAdd = validCode && !duplicate && typeof newSchema === "object" && !!newSchema.title?.trim();
  function remove(field: string) {
    const next = { ...properties };
    delete next[field];
    onChange({ ...schema, properties: next, required: required.filter(item => item !== field) }, keyAttributes?.filter(key => key !== field));
  }
  function openAdd() {
    setEditing(null); setName(""); setNewSchema({ type: "string" }); setNewRequired(false); setNewKey(false); setNewNetworkKeys(undefined); setAdding(true);
  }
  function openEdit(field: string, value: Schema | boolean) {
    setEditing(field); setName(field); setNewSchema(value); setNewRequired(required.includes(field));
    setNewKey(keyAttributes?.includes(field) ?? false); setNewNetworkKeys(field === "rules" ? networkRuleKeys : undefined); setAdding(true);
  }
  function saveField() {
    if (!editing && !canAdd) return;
    const code = editing ?? name.trim();
    const nextRequired = required.filter(item => item !== code);
    if (newRequired) nextRequired.push(code);
    const nextKeys = keyAttributes?.filter(key => key !== code);
    if (newKey) nextKeys?.push(code);
    onChange({ ...schema, type: schema.type ?? "object", properties: { ...properties, [code]: newSchema }, required: nextRequired }, newNetworkKeys ?? nextKeys);
    setAdding(false);
  }
  const entries = Object.entries(properties);
  return <div className="type-schema">
    {entries.length > 0 ? <div className="type-table-wrap"><table className="type-table type-attributes" aria-label="Атрибуты">
      <thead><tr><th>Код</th><th>Название</th><th>Тип</th><th>Обязательный</th>{keyAttributes && <th>Ключ уникальности</th>}<th>Действия</th></tr></thead>
      <tbody>{entries.map(([field, value]) => {
        const definition = typeof value === "object" ? value : undefined;
        const kind = definition?.enum ? "enum" : definition?.type;
        const kindLabel = TYPES.find(([code]) => code === kind)?.[1] ?? (typeof value === "boolean" ? "Специальное" : "—");
        return <tr key={field}>
          <td><button type="button" className="type-attribute-link" aria-label={`${disabled ? "Посмотреть" : "Редактировать"} атрибут ${field}`} onClick={() => openEdit(field, value)}>{field}</button></td><td>{definition?.title || "—"}</td><td>{kindLabel}</td><td>{required.includes(field) ? "Да" : "Нет"}</td>
          {keyAttributes && <td><input type="checkbox" aria-label={`Ключ уникальности ${field}`} disabled={disabled || value === false} checked={keyAttributes.includes(field)} onChange={e => onChange(schema, e.target.checked ? [...keyAttributes, field] : keyAttributes.filter(key => key !== field))} /></td>}
          <td>{!disabled ? <button type="button" className="type-danger" aria-label={`Удалить атрибут ${field}`} onClick={() => remove(field)}>Удалить</button> : "—"}</td>
        </tr>;
      })}</tbody>
    </table></div> : <p className="type-note">Поля ещё не настроены.</p>}
    {!disabled && <div className="type-actions type-schema-actions"><button type="button" onClick={openAdd}>Добавить атрибут</button>{footerAction}</div>}
    <Modal opened={adding} onClose={() => setAdding(false)} title={editing ? (disabled ? "Просмотр атрибута" : "Редактор атрибута") : "Добавить атрибут"} size={760} radius="lg" centered closeOnClickOutside={false} classNames={{ content: "type-dialog", header: "type-dialog-header", title: "type-dialog-title", overlay: "type-dialog-overlay" }}>
      <div className="type-page type-add-form">
        <FieldEditor field={editing ?? "нового атрибута"} value={newSchema} required={newRequired} disabled={disabled} onChange={(value, keys) => { setNewSchema(value); if (keys) setNewNetworkKeys(keys); }} onRequired={setNewRequired} selectedKey={newKey} onKey={keyAttributes ? setNewKey : undefined} networkRuleKeys={newNetworkKeys} adding codeControl={<div>
          <label>Код атрибута{!editing && <small className="type-note">Обязательно</small>}<input required autoComplete="off" value={name} readOnly={!!editing} onChange={e => setName(e.target.value)} aria-invalid={!editing && !!name.trim() && (!validCode || duplicate)} data-autofocus /></label>
          {!editing && duplicate && <p role="alert" className="type-error">Атрибут с таким кодом уже существует.</p>}
          {!editing && name.trim() && !validCode && <p role="alert" className="type-error">Код должен начинаться с латинской строчной буквы и содержать только строчные буквы, цифры или подчёркивания.</p>}
        </div>} />
        <div className="type-actions type-modal-actions"><button type="button" onClick={() => setAdding(false)}>{disabled ? "Закрыть" : "Отмена"}</button>{!disabled && <button type="button" className="type-primary" disabled={!editing && !canAdd} onClick={saveField}>{editing ? "Сохранить атрибут" : "Добавить атрибут"}</button>}</div>
      </div>
    </Modal>
  </div>;
}
