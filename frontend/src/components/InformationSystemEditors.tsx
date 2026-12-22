import { Alert, Button, Group, Loader, Modal, TextInput } from "@mantine/core";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { errorText } from "./InformationSystemForm";

export type Editor = { username: string; created_at: string; created_by: string };

export default function InformationSystemEditors({ id, editors, loading, failed, retry, isAdmin }: { id: string; editors?: Editor[]; loading: boolean; failed: boolean; retry: () => void; isAdmin: boolean }) {
  const client = useQueryClient();
  const [username, setUsername] = useState("");
  const [removing, setRemoving] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function change(remove?: string) {
    setBusy(true); setError("");
    try {
      await api(`/cis/${id}/editors${remove ? `/${encodeURIComponent(remove)}` : ""}`, remove ? { method: "DELETE" } : { method: "POST", body: JSON.stringify({ username: username.trim() }) });
      if (!remove) setUsername("");
      setRemoving(null);
      await client.invalidateQueries();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  return <>
    <h2>Права на изменение</h2>
    <p>Перечень учётных записей с ролью редактора, которым разрешено изменять состав ИС и данные её CI. Администратор управляет всеми ИС.</p>
    {error && <Alert color="red" role="alert">{error}</Alert>}
    {isAdmin && <form onSubmit={event => { event.preventDefault(); void change(); }}><Group align="end" my="md"><TextInput label="Учётная запись" description="Имя пользователя или сервисного клиента (preferred_username)" value={username} onChange={event => setUsername(event.currentTarget.value)} required maxLength={255} /><Button type="submit" color="#395e66" loading={busy && !removing} disabled={!username.trim() || busy}>Добавить</Button></Group></form>}
    {loading ? <Loader /> : failed ? <p role="alert">Не удалось загрузить перечень. <Button onClick={retry}>Повторить</Button></p> : !editors?.length ? <p>Перечень пуст. Изменение состава ИС доступно администратору.</p> : <div className="is-table-wrap" tabIndex={0} aria-label="Перечень учётных записей"><table className="is-table"><thead><tr><th>Учётная запись</th><th>Кто добавил</th><th>Дата</th>{isAdmin && <th>Действия</th>}</tr></thead><tbody>{editors.map(editor => <tr key={editor.username}><td>{editor.username}</td><td>{editor.created_by}</td><td>{new Date(editor.created_at).toLocaleString("ru-RU")}</td>{isAdmin && <td><Button variant="outline" color="red" disabled={busy} onClick={() => { setRemoving(editor.username); setError(""); }}>Удалить</Button></td>}</tr>)}</tbody></table></div>}
    <Modal opened={removing !== null} onClose={() => { if (!busy) setRemoving(null); }} title="Удаление учётной записи" closeOnClickOutside={false}>
      <p>Удалить «{removing}» из перечня ИС?</p>
      {error && <Alert color="red" role="alert">{error}</Alert>}
      <Group justify="flex-end"><Button variant="default" disabled={busy} onClick={() => setRemoving(null)}>Отмена</Button><Button color="red" loading={busy} onClick={() => removing && void change(removing)}>Удалить</Button></Group>
    </Modal>
  </>;
}
