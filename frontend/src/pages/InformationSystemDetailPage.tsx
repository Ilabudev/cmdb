import { Button, Loader } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "react-oidc-context";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";

type CI = { id: string; type_id: number; name: string; attributes: Record<string, unknown> };
type CIType = { code: string };

export default function InformationSystemDetailPage() {
  const { id } = useParams();
  const auth = useAuth();
  const query = useQuery({
    queryKey: ["information-system", auth.user?.profile.sub, id],
    queryFn: async ({ signal }) => {
      const ci = await api<CI>(`/cis/${encodeURIComponent(id ?? "")}`, { signal });
      const type = await api<CIType>(`/ci-types/${ci.type_id}`, { signal });
      if (type.code !== "information_system" || ci.id !== id || typeof ci.attributes.code !== "string") {
        throw new Error("Объект не является информационной системой");
      }
      return { name: ci.name, code: ci.attributes.code };
    },
    retry: false,
  });

  return <div className="is-page">
    <Link className="is-back" to="/information-systems">← Информационные системы</Link>
    {query.isPending ? <div role="status" className="is-message"><Loader size="sm" /> Загрузка карточки ИС…</div> :
      query.isError ? <div role="alert" className="is-message">Не удалось загрузить карточку ИС. <Button className="is-button" variant="outline" onClick={() => query.refetch()}>Повторить</Button></div> :
        <>
          <h1>{query.data.name}</h1>
          <p className="is-code">{query.data.code}</p>
          <section className="is-card is-detail">
            <div role="tablist" aria-label="Карточка ИС"><button type="button" role="tab" aria-selected="true" aria-controls="is-composition" id="is-composition-tab">Состав</button></div>
            <div role="tabpanel" aria-labelledby="is-composition-tab" id="is-composition">Просмотр состава ИС будет доступен в F-02.</div>
          </section>
        </>}
  </div>;
}
