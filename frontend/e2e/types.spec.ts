import { expect, test, type Page } from "@playwright/test";

const AUTHORITY = "https://sso.test/realms/cmdb";
const TYPE = { id: 1, code: "cluster", name: "Кластер", is_system: false, description: null, icon: null,
  attribute_schema: { type: "object", properties: { legacy: { type: "string" } }, required: [] } };

async function login(page: Page, role: string) {
  await page.route(`${AUTHORITY}/**`, route => route.fulfill({ status: 404, body: "" }));
  const user = { access_token: "test-token", token_type: "Bearer", scope: "openid profile", profile: { sub: role, preferred_username: role }, expires_at: Math.floor(Date.now() / 1000) + 3600 };
  await page.addInitScript(([key, value]) => sessionStorage.setItem(key, value), [`oidc.user:${AUTHORITY}:cmdb-ui`, JSON.stringify(user)]);
  await page.route("**/api/v1/me", route => route.fulfill({ json: { role, username: role } }));
  await page.route("**/api/v1/ci-types", route => route.fulfill({ json: [TYPE] }));
  await page.route("**/api/v1/relation-types", route => route.fulfill({ json: [] }));
}

test("С7: администратор добавляет атрибут с типом и ограничением без JSON", async ({ page }) => {
  await login(page, "admin");
  let sent: Record<string, unknown> | undefined;
  await page.route("**/api/v1/ci-types", async route => {
    if (route.request().method() === "POST") {
      sent = route.request().postDataJSON();
      await route.fulfill({ status: 201, json: { ...TYPE, ...sent, id: 2 } });
    } else await route.fulfill({ json: [TYPE] });
  });
  await page.goto("/admin/types");
  await expect(page.getByRole("table", { name: "Типы CI", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Создать тип" }).click();
  await expect(page.getByRole("dialog", { name: "Редактор типа CI" })).toBeVisible();
  await page.getByLabel("Код типа").fill("k8s_cluster");
  await page.getByLabel("Название типа").fill("Kubernetes");
  await page.getByRole("button", { name: "Добавить атрибут", exact: true }).click();
  const form = page.getByRole("dialog", { name: "Добавить атрибут" });
  await expect(form.getByLabel("Код атрибута")).toBeFocused();
  await form.getByLabel("Код атрибута").fill("9invalid");
  await expect(form.getByRole("button", { name: "Добавить атрибут", exact: true })).toBeDisabled();
  await form.getByRole("button", { name: "Отмена" }).click();
  await expect(form).not.toBeVisible();
  await page.getByRole("button", { name: "Добавить атрибут", exact: true }).click();
  await expect(form.getByLabel("Код атрибута")).toHaveValue("");
  await form.getByLabel("Код атрибута").fill("nodes");
  await expect(form.getByRole("button", { name: "Добавить атрибут", exact: true })).toBeDisabled();
  await form.getByLabel("Название").fill("Число узлов");
  await form.getByLabel("Тип данных").selectOption("integer");
  await form.getByLabel("Минимум").fill("1");
  await form.getByLabel("Обязательный атрибут").check();
  await form.getByRole("button", { name: "Добавить атрибут", exact: true }).click();
  await expect(page.getByRole("table", { name: "Атрибуты" }).getByRole("button", { name: "Редактировать атрибут nodes" })).toBeVisible();
  await page.getByRole("button", { name: "Редактировать атрибут nodes" }).click();
  const edit = page.getByRole("dialog", { name: "Редактор атрибута" });
  await expect(edit.getByLabel("Минимум")).toHaveValue("1");
  await edit.getByLabel("Минимум").fill("2");
  await edit.getByRole("button", { name: "Сохранить атрибут" }).click();
  await page.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(page.getByText("Изменения сохранены.")).toBeVisible();
  expect(sent).toMatchObject({ code: "k8s_cluster", attribute_schema: { type: "object", properties: { nodes: { type: "integer", minimum: 2 } }, required: ["nodes"] } });
});

test("FR-6: удаление показывает фактические значения и требует нового подтверждения", async ({ page }) => {
  await login(page, "admin");
  const report = { compatible: true, affected_count: 1, confirmation_token: "token", conflicts: [], removals: [{ id: "ci-1", name: "Объект 1", fields: ["legacy"], values: [{ field: "legacy", value: false }] }] };
  await page.route("**/api/v1/ci-types/1/preview", route => route.fulfill({ json: report }));
  let updates = 0;
  await page.route("**/api/v1/ci-types/1?*", route => {
    updates++;
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("confirm_removed_count")).toBe("1");
    if (updates === 1) {
      expect(params.get("confirmation_token")).toBe("token");
      return route.fulfill({ status: 409, json: { detail: { ...report, confirmation_token: "changed", removals: [{ ...report.removals[0], values: [{ field: "legacy", value: null }] }] } } });
    }
    expect(params.get("confirmation_token")).toBe("changed");
    return route.fulfill({ json: { ...TYPE, attribute_schema: route.request().postDataJSON().attribute_schema } });
  });
  await page.goto("/admin/types");
  await page.getByRole("button", { name: /Кластер/ }).click();
  await page.getByRole("button", { name: "Удалить атрибут legacy" }).click();
  const apply = page.getByRole("button", { name: "Применить изменения" });
  await expect(apply).toBeDisabled();
  await page.getByRole("button", { name: "Проверить совместимость" }).click();
  await expect(page.getByRole("cell", { name: "false", exact: true })).toBeVisible();
  await expect(apply).toBeDisabled();
  const confirm = page.getByLabel("Подтверждаю удаление значений в 1 записях");
  await confirm.check();
  await apply.click();
  await expect(page.getByRole("cell", { name: "null", exact: true })).toBeVisible();
  await expect(confirm).not.toBeChecked();
  await expect(apply).toBeDisabled();
  await confirm.check();
  await apply.click();
  await expect(page.getByText("Изменения сохранены.")).toBeVisible();
  expect(updates).toBe(2);
});

test("FR-18: пользователь с ролью editor может только просматривать типы", async ({ page }) => {
  await login(page, "editor");
  await page.goto("/admin/types");
  await page.getByRole("button", { name: /Кластер/ }).click();
  await expect(page.getByRole("button", { name: "Создать тип" })).toHaveCount(0);
  await expect(page.getByLabel("Название типа")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Проверить совместимость" })).toHaveCount(0);
});

test("FR-7/32: пары типов и ключ атрибута проверяются перед применением", async ({ page }) => {
  await login(page, "admin");
  const relation = { id: 3, code: "runs_on", name: "Работает на", reverse_name: "Хостит", allowed_pairs: [], key_attributes: [], propagates_impact: true, is_system: true, attribute_schema: { type: "object", properties: {} } };
  await page.route("**/api/v1/relation-types", route => route.fulfill({ json: [relation] }));
  await page.route("**/api/v1/ci-types", route => route.fulfill({ json: [TYPE, { ...TYPE, id: 2, code: "vm", name: "ВМ" }] }));
  let proposed: Record<string, unknown> | undefined;
  await page.route("**/api/v1/relation-types/3/preview", route => {
    proposed = route.request().postDataJSON();
    return route.fulfill({ json: { compatible: false, affected_count: 0, confirmation_token: null, removals: [], conflicts: [{ id: "relation-1", fields: { key_attributes: "Дубль связи relation-2" } }] } });
  });
  await page.goto("/admin/types");
  await page.getByRole("button", { name: "Типы связей", exact: true }).click();
  await expect(page.getByRole("table", { name: "Типы связей", exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Работает на/ }).click();
  await expect(page.getByRole("dialog", { name: "Редактор типа связи" })).toBeVisible();
  await page.getByRole("button", { name: "Добавить пару" }).click();
  await page.getByLabel("Источник 1").selectOption("cluster");
  await page.getByLabel("Цель 1").selectOption("vm");
  await page.getByRole("button", { name: "Добавить атрибут", exact: true }).click();
  const form = page.getByRole("dialog", { name: "Добавить атрибут" });
  await form.getByLabel("Код атрибута").fill("path");
  await form.getByLabel("Название").fill("Путь");
  await form.getByLabel("Ключ уникальности").check();
  await form.getByRole("button", { name: "Добавить атрибут", exact: true }).click();
  await page.getByRole("button", { name: "Проверить совместимость" }).click();
  await expect(page.getByText("key_attributes: Дубль связи relation-2")).toBeVisible();
  await expect(page.getByRole("button", { name: "Применить изменения" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Удалить тип", exact: true })).toHaveCount(0);
  expect(proposed).toMatchObject({ allowed_pairs: [{ source: "cluster", target: "vm" }], key_attributes: ["path"], attribute_schema: { properties: { path: { type: "string" } } } });
});
