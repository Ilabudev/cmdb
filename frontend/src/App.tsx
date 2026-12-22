import { AppShell, Burger, Button, Center, Group, Loader, NavLink, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useAuth } from "react-oidc-context";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";

import AuditPage from "./pages/AuditPage";
import CIDetailPage from "./pages/CIDetailPage";
import CIListPage from "./pages/CIListPage";
import ImportPage from "./pages/ImportPage";
import TypesPage from "./pages/TypesPage";
import InformationSystemsPage from "./pages/InformationSystemsPage";
import InformationSystemDetailPage from "./pages/InformationSystemDetailPage";
import "./pages/information-systems.css";

const NAV = [
  { to: "/information-systems", label: "Информационные системы" },
  { to: "/cis", label: "Конфигурационные единицы" },
  { to: "/import", label: "Импорт" },
  { to: "/audit", label: "История изменений" },
  { to: "/admin/types", label: "Типы (админ)" },
];

export default function App() {
  const auth = useAuth();
  const { pathname } = useLocation();
  const [opened, { toggle, close }] = useDisclosure();

  if (auth.isLoading) {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  if (!auth.isAuthenticated) {
    return (
      <Center h="100vh">
        <Button onClick={() => auth.signinRedirect()}>Войти через SSO</Button>
      </Center>
    );
  }

  return (
    <AppShell className="cmdb-shell" header={{ height: 56 }} navbar={{ width: 248, breakpoint: "sm", collapsed: { mobile: !opened } }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Group gap="sm">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Меню" aria-expanded={opened} aria-controls="cmdb-nav" />
            <Title order={3}>CMDB</Title>
          </Group>
          <Group>
            <span className="cmdb-profile">{auth.user?.profile.preferred_username}</span>
            <Button variant="subtle" onClick={() => auth.signoutRedirect()}>
              Выйти
            </Button>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs" id="cmdb-nav" aria-label="Основная навигация">
        {NAV.map((n) => (
          <NavLink key={n.to} component={Link} to={n.to} label={n.label} active={pathname.startsWith(n.to)} aria-current={pathname.startsWith(n.to) ? "page" : undefined} onClick={close} />
        ))}
      </AppShell.Navbar>
      <AppShell.Main>
        <Routes>
          <Route path="/" element={<Navigate to="/cis" replace />} />
          <Route path="/cis" element={<CIListPage />} />
          <Route path="/cis/:id" element={<CIDetailPage />} />
          <Route path="/information-systems" element={<InformationSystemsPage />} />
          <Route path="/information-systems/:id" element={<InformationSystemDetailPage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/admin/types" element={<TypesPage />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  );
}
