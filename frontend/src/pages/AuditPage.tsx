import AuditTrail from "../components/AuditTrail";

// FR-17: общая история с фильтрами и детализацией выбранного события.
export default function AuditPage() {
  return <div className="is-page"><h1>История изменений</h1><section className="is-card" style={{ padding: 24, marginTop: 24 }}><AuditTrail /></section></div>;
}
