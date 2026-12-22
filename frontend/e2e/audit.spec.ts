import { expect, test } from "@playwright/test";

const AUTHORITY = "https://sso.test/realms/cmdb";
const actor = "reader";
const events = [
  { id: 2, entity: "ci", entity_id: "ci-1", action: "update", actor: "admin", at: "2026-12-22T14:35:00Z", source: "api", import_id: null, changes: { attributes: { old: { ram_gb: 8, ip: "192.0.2.1" }, new: { ram_gb: 16, ip: "192.0.2.1" } } } },
  { id: 1, entity: "is_editor", entity_id: "system-1", action: "create", actor: "admin", at: "2026-12-22T14:15:00Z", source: "api", import_id: null, changes: { username: { old: null, new: "operator" } } },
];

test.beforeEach(async ({ page }) => {
  await page.route(`${AUTHORITY}/**`, route => route.fulfill({ status: 404, body: "" }));
  await page.addInitScript(([key, value]) => sessionStorage.setItem(key, value), [
    `oidc.user:${AUTHORITY}:cmdb-ui`, JSON.stringify({ access_token: "test-token", token_type: "Bearer", profile: { sub: actor, preferred_username: actor }, expires_at: Math.floor(Date.now() / 1000) + 3600 }),
  ]);
  await page.route("**/api/v1/me", route => route.fulfill({ json: { username: actor, role: "viewer" } }));
  await page.route("**/api/v1/audit?*", route => {
    const params = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: events.filter(event => (!params.get("actor") || params.get("actor") === event.actor) && (!params.get("entity") || params.get("entity") === event.entity)) });
  });
});

test("FR-17: выбор события, изменённые поля и фильтры общей истории", async ({ page }) => {
  await page.goto("/audit");
  await expect(page.getByText("Читатель", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Типы (админ)" })).toHaveCount(0);
  const history = page.getByRole("table", { name: "Хронология изменений" });
  const detail = page.locator(".audit-detail");
  await expect(history.getByRole("radio").first()).toBeChecked();
  await expect(detail.getByRole("cell", { name: "ram_gb" })).toBeVisible();
  await expect(detail.getByRole("cell", { name: "16", exact: true })).toBeVisible();
  await expect(detail.getByRole("cell", { name: "ip", exact: true })).toHaveCount(0);
  await history.getByRole("radio").nth(1).check();
  await expect(detail.getByRole("cell", { name: "operator" })).toBeVisible();
  await expect(detail.getByRole("cell", { name: "ram_gb" })).toHaveCount(0);
  await page.getByLabel("Тип объекта").selectOption("ci");
  await page.getByRole("button", { name: "Применить" }).click();
  await expect(history.getByRole("radio")).toHaveCount(1);
  await expect(detail.getByRole("cell", { name: "16", exact: true })).toBeVisible();
  await page.getByLabel("Автор").fill("unknown");
  await page.getByRole("button", { name: "Применить" }).click();
  await expect(page.getByText("Нет событий по заданным условиям.")).toBeVisible();
  await expect(detail).toHaveCount(0);
  await page.getByRole("button", { name: "Сбросить" }).click();
  await expect(history.getByRole("radio")).toHaveCount(2);
});

test("FR-17: пользовательский атрибут status сохраняет исходное значение", async ({ page }) => {
  await page.route("**/api/v1/audit?*", route => route.fulfill({ json: [{
    ...events[0], changes: {
      status: { old: "maintenance", new: "active" },
      attributes: { old: { status: "active" }, new: { status: "__proto__" } },
    },
  }] }));
  await page.goto("/audit");
  const detail = page.locator(".audit-detail");
  const standard = detail.getByRole("row").filter({ has: page.getByRole("cell", { name: "Статус", exact: true }) });
  const custom = detail.getByRole("row").filter({ has: page.getByRole("cell", { name: "status", exact: true }) });
  await expect(standard.getByRole("cell", { name: "Активна", exact: true })).toBeVisible();
  await expect(custom.getByRole("cell", { name: "active", exact: true })).toBeVisible();
  await expect(custom.getByRole("cell", { name: "__proto__", exact: true })).toBeVisible();
});
