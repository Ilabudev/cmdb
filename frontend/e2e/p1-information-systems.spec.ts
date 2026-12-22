import { expect, test, type Page } from "@playwright/test";

const authority = "https://sso.test/realms/cmdb";
const id = "d52f8001-6a66-4147-8e96-d616226a2222";
const ciId = "d52f8001-6a66-4147-8e96-d616226a3333";
const system = { id, type_id: 1, name: "Биллинг", status: "active", updated_at: "2026-12-22T12:00:00Z", owner: "Владелец", description: "Платежи", attributes: { code: "BILL", kind: "business", criticality: "business_critical", sla: "99,9%" }, tags: [] };
const types = [{ id: 1, code: "information_system", name: "Информационная система", attribute_schema: {} }, { id: 2, code: "vm", name: "Виртуальная машина", attribute_schema: {} }, { id: 3, code: "server", name: "Сервер", attribute_schema: {} }];
const ci = { id: ciId, type_id: 2, name: "bill-vm01", status: "active", owner: "ops", attributes: { ip: "10.0.0.1" } };

async function mock(page: Page, role: "viewer" | "editor" | "admin", username = role as string) {
  let editors = [{ username: "editor", created_at: "2026-12-22T12:00:00Z", created_by: "admin" }];
  let record = { ...system };
  let deleted = false;
  await page.route(`${authority}/**`, route => route.fulfill({ status: 404, body: "" }));
  await page.addInitScript(([key, value]) => sessionStorage.setItem(key, value), [`oidc.user:${authority}:cmdb-ui`, JSON.stringify({ access_token: "test-token", token_type: "Bearer", scope: "openid profile", profile: { sub: username, preferred_username: username }, expires_at: Math.floor(Date.now() / 1000) + 3600 })]);
  await page.route("**/api/v1/me", route => route.fulfill({ json: { username, role } }));
  await page.route("**/api/v1/ci-types", route => route.fulfill({ json: types }));
  await page.route("**/api/v1/ci-types/1", route => route.fulfill({ json: types[0] }));
  await page.route("**/api/v1/information-systems?*", route => route.fulfill({ json: { items: [], registry_total: 0, total: 0, limit: 50, offset: 0 } }));
  await page.route("**/api/v1/cis?*", route => {
    const params = new URL(route.request().url()).searchParams;
    const list = (!params.has("type_id") || params.getAll("type_id").includes("2")) && (!params.has("q") || ci.name.includes(params.get("q")!)) ? [ci] : [];
    return route.fulfill({ json: { items: list, total: list.length, limit: 25, offset: 0 } });
  });
  await page.route(`**/api/v1/cis/${id}/editors`, async route => {
    if (route.request().method() === "POST") {
      const created = { username: route.request().postDataJSON().username, created_at: "2026-12-22T13:00:00Z", created_by: "admin" };
      editors.push(created);
      return route.fulfill({ status: 201, json: created });
    }
    return route.fulfill({ json: editors });
  });
  await page.route(`**/api/v1/cis/${id}/editors/*`, route => { editors = editors.filter(editor => editor.username !== decodeURIComponent(new URL(route.request().url()).pathname.split("/").at(-1)!)); return route.fulfill({ status: 204 }); });
  await page.route(`**/api/v1/cis/${id}`, route => {
    const method = route.request().method();
    if (method === "PATCH") {
      const data = route.request().postDataJSON();
      if (data.attributes.code === "DUP") return route.fulfill({ status: 409, json: { detail: { attributes: { code: "Код ИС уже занят" } } } });
      record = { ...record, ...data };
    }
    if (method === "DELETE") { deleted = true; return route.fulfill({ status: 204 }); }
    return deleted ? route.fulfill({ status: 404 }) : route.fulfill({ json: record });
  });
  await page.route(`**/api/v1/cis/${id}/deleted`, route => deleted ? route.fulfill({ json: { ...record, deleted_at: "2026-12-22T14:00:00Z" } }) : route.fulfill({ status: 404 }));
  await page.route(`**/api/v1/cis/${id}/restore`, route => { deleted = false; record = { ...record, ...route.request().postDataJSON() }; return route.fulfill({ json: { ci: record, restored_relation_ids: [], skipped_relations: [] } }); });
}

test("С13: состав, поиск, таблица, сведения и права чтения", async ({ page }) => {
  await mock(page, "viewer");
  await page.goto(`/information-systems/${id}`);
  await expect(page.getByRole("button", { name: "Виртуальная машина (1)" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Сервер (0)" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Добавить CI" })).toHaveCount(0);
  await page.getByRole("button", { name: "Виртуальная машина (1)" }).click();
  await expect(page.getByRole("link", { name: "bill-vm01" })).toBeVisible();
  await page.getByLabel("Поиск в составе").fill("bill");
  await page.getByRole("button", { name: "Таблица", exact: true }).click();
  await expect(page.getByRole("link", { name: "bill-vm01" })).toBeVisible();
  await page.getByLabel("Поиск в составе").fill("missing");
  await expect(page.getByText("В составе нет подходящих CI.")).toBeVisible();
  await page.getByRole("tab", { name: "Сведения" }).click();
  await expect(page.getByText("99,9%")).toBeVisible();
  await page.getByRole("tab", { name: "Права на изменение" }).click();
  await expect(page.getByRole("cell", { name: "editor", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Удалить", exact: true })).toHaveCount(0);
  await page.getByRole("tab", { name: "Состав" }).click();
  await expect(page.getByLabel("Поиск в составе")).toHaveValue("missing");
});

test("С12: администратор назначает УЗ, редактирует, удаляет и восстанавливает ИС", async ({ page }) => {
  await mock(page, "admin");
  await page.goto(`/information-systems/${id}`);
  await page.getByRole("tab", { name: "Права на изменение" }).click();
  await page.getByLabel("Учётная запись").fill("service-client");
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  const row = page.getByRole("row").filter({ hasText: "service-client" });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Удалить" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Удалить" }).click();
  await expect(row).toHaveCount(0);
  await page.getByRole("button", { name: "Редактировать" }).click();
  await page.getByLabel("Код ИС").fill("DUP");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByText("Код ИС уже занят", { exact: true })).toBeVisible();
  await page.getByLabel("Код ИС").fill("NEW");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByText("NEW", { exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Сведения" }).click();
  await page.getByRole("button", { name: "Удалить", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Удалить", exact: true }).click();
  await page.getByRole("button", { name: "Восстановить" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Восстановить" }).click();
  await expect(page.getByRole("button", { name: "Редактировать" })).toBeVisible();
});

test("С13: редактор в перечне может добавить CI", async ({ page }) => {
  await mock(page, "editor");
  await page.goto(`/information-systems/${id}`);
  await expect(page.getByRole("link", { name: "Добавить CI" })).toHaveAttribute("href", `/cis?is_id=${id}&create=1`);
  await expect(page.getByRole("button", { name: "Редактировать" })).toHaveCount(0);
});


test("NFR-9: конфликт ИС сохраняет ввод и повторно сверяет версию", async ({ page }) => {
  await mock(page, "admin");
  const latest1 = { ...system, owner: "Другой владелец", updated_at: "2026-12-22T12:01:00Z", attributes: { ...system.attributes, sla: "99,95%" } };
  const latest2 = { ...latest1, owner: "Третий владелец", updated_at: "2026-12-22T12:02:00Z" };
  let attempts = 0;
  await page.route(`**/api/v1/cis/${id}`, route => {
    if (route.request().method() !== "PATCH") return route.fallback();
    const body = route.request().postDataJSON();
    attempts += 1;
    if (attempts <= 2) {
      expect(body.updated_at).toBe(attempts === 1 ? system.updated_at : latest1.updated_at);
      if (attempts === 2) expect(body.attributes.sla).toBe("99,95%");
      return route.fulfill({ status: 409, json: { detail: { code: "ci_conflict", current: attempts === 1 ? latest1 : latest2 } } });
    }
    expect(body.updated_at).toBe(latest2.updated_at);
    expect(body.owner).toBe("Мой владелец");
    expect(body.attributes.sla).toBe("99,95%");
    return route.fulfill({ json: { ...latest2, ...body } });
  });
  await page.goto(`/information-systems/${id}`);
  await page.getByRole("button", { name: "Редактировать" }).click();
  await page.getByLabel("Владелец", { exact: true }).fill("Мой владелец");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByRole("radio", { name: "Мой ввод: Мой владелец" })).toBeChecked();
  await expect(page.getByRole("radio", { name: "Актуальное: 99,95%" })).toBeChecked();
  await page.getByRole("button", { name: "Применить выбор" }).click();
  await expect(page.getByLabel("SLA")).toHaveValue("99,95%");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByRole("radio", { name: "Актуальное: Третий владелец" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Мой ввод: Мой владелец" })).toBeChecked();
  await page.getByRole("button", { name: "Применить выбор" }).click();
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(attempts).toBe(3);
});
