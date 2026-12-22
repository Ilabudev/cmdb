import { expect, test, type Page } from "@playwright/test";

const AUTHORITY = "https://sso.test/realms/cmdb";
const BILL = "d52f8001-6a66-4147-8e96-d616226a2222";
const DNS = "d52f8002-6a66-4147-8e96-d616226a2222";
const systems = [
  { id: BILL, code: "BILL", name: "Биллинг", kind: "business", criticality: "business_critical", status: "active", ci_count: 7 },
  { id: DNS, code: "DNS", name: "Служба DNS", kind: "infrastructure", criticality: "mission_critical", status: "decommissioned", ci_count: 0 },
];

async function login(page: Page) {
  await page.route(`${AUTHORITY}/**`, route => route.fulfill({ status: 404, body: "" }));
  await page.route("**/api/v1/me", route => route.fulfill({ json: { username: "editor", role: "editor" } }));
  await page.route("**/api/v1/ci-types", route => route.fulfill({ json: [{ id: 1, code: "information_system", name: "Информационная система", attribute_schema: {} }] }));
  await page.route("**/api/v1/cis?*", route => route.fulfill({ json: { items: [], total: 0, limit: 50, offset: 0 } }));
  await page.route("**/api/v1/cis/*/editors", route => route.fulfill({ json: [] }));
  const user = {
    access_token: "test-token", token_type: "Bearer", scope: "openid profile",
    profile: { sub: "editor", preferred_username: "editor" }, expires_at: Math.floor(Date.now() / 1000) + 3600,
  };
  await page.addInitScript(([key, value]) => sessionStorage.setItem(key, value), [`oidc.user:${AUTHORITY}:cmdb-ui`, JSON.stringify(user)]);
}

async function mockRegistry(page: Page, handle: (params: URLSearchParams) => { items: typeof systems; total: number; registry_total: number; limit: number; offset: number } = params => {
  const query = (params.get("q") ?? "").toLowerCase();
  const filtered = systems.filter(system => (!query || system.name.toLowerCase().includes(query) || system.code.toLowerCase().includes(query)) &&
    (["kind", "criticality", "status"] as const).every(field => !params.getAll(field).length || params.getAll(field).includes(system[field])) &&
    (params.get("editable_only") !== "true" || system.id === BILL));
  return { items: filtered, total: filtered.length, registry_total: systems.length, limit: Number(params.get("limit")), offset: Number(params.get("offset")) };
}) {
  await page.route("**/api/v1/information-systems?*", route => route.fulfill({ json: handle(new URL(route.request().url()).searchParams) }));
}

test("US-F01-01: поиск по имени и коду, пустой результат и реальная карточка", async ({ page }) => {
  await login(page);
  await mockRegistry(page);
  await page.route(`**/api/v1/cis/${BILL}`, route => route.fulfill({ json: { id: BILL, type_id: 1, name: "Биллинг", attributes: { code: "BILL" } } }));
  await page.route("**/api/v1/ci-types/1", route => route.fulfill({ json: { code: "information_system" } }));
  await page.goto("/cis");
  await page.getByRole("link", { name: "Информационные системы" }).click();
  await expect(page.getByRole("heading", { name: "Информационные системы" })).toBeVisible();
  await expect(page.getByText("Найдено ИС: 2 из 2")).toBeVisible();
  const search = page.getByLabel("Поиск ИС");
  for (const query of ["  бИЛл  ", "bill"]) {
    await search.fill(query);
    await expect(page.getByText("Найдено ИС: 1 из 2")).toBeVisible();
    await expect(page.getByRole("link", { name: "Биллинг" })).toBeVisible();
  }
  await search.fill("нет такой системы");
  await expect(page.getByText("Найдено ИС: 0 из 2")).toBeVisible();
  await expect(page.getByText("По заданным фильтрам ничего не найдено.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Следующая страница" })).toBeDisabled();
  await search.fill("bill");
  await page.getByRole("link", { name: "Биллинг" }).click();
  await expect(page).toHaveURL(new RegExp(`/information-systems/${BILL}$`));
  await expect(page.getByRole("heading", { name: "Биллинг" })).toBeVisible();
  await expect(page.getByText("BILL", { exact: true })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Состав" })).toHaveAttribute("aria-selected", "true");
});

test("US-F01-02/03: накопление фильтров, область прав, очистка и сброс", async ({ page }) => {
  await login(page);
  await mockRegistry(page);
  await page.goto("/information-systems");
  await expect(page.getByText("Найдено ИС: 2 из 2")).toBeVisible();
  const kind = page.getByRole("textbox", { name: "Вид ИС", exact: true });
  await kind.click();
  await page.getByRole("option", { name: "Прикладная" }).click();
  await expect(page.getByText("Найдено ИС: 1 из 2")).toBeVisible();
  if (!(await page.getByRole("option", { name: "Служебная" }).isVisible())) await kind.click();
  const repeated = page.waitForRequest(request => new URL(request.url()).searchParams.getAll("kind").length === 2);
  await page.getByRole("option", { name: "Служебная" }).click();
  expect(new URL((await repeated).url()).searchParams.getAll("kind")).toEqual(["business", "infrastructure"]);
  await kind.press("Escape");
  await page.getByRole("textbox", { name: "Критичность", exact: true }).click();
  await page.getByRole("option", { name: "Бизнес-критичная" }).click();
  await page.getByRole("textbox", { name: "Критичность", exact: true }).press("Escape");
  await page.getByRole("textbox", { name: "Статус", exact: true }).click();
  await page.getByRole("option", { name: "Активная" }).click();
  await page.getByRole("textbox", { name: "Статус", exact: true }).press("Escape");
  const owned = page.getByLabel("Только ИС, доступные мне для редактирования");
  const filtered = page.waitForRequest(request => new URL(request.url()).searchParams.get("editable_only") === "true");
  await owned.check();
  expect(new URL((await filtered).url()).searchParams.get("criticality")).toBe("business_critical");
  await page.getByLabel("Поиск ИС").fill("DNS");
  await expect(page.getByText("Найдено ИС: 0 из 2")).toBeVisible();
  await page.getByLabel("Поиск ИС").clear();
  await expect(page.getByText("Найдено ИС: 1 из 2")).toBeVisible();
  await owned.uncheck();
  await expect(page.getByText("Найдено ИС: 1 из 2")).toBeVisible();
  await page.getByRole("button", { name: "Сбросить" }).click();
  await expect(page.getByText("Найдено ИС: 2 из 2")).toBeVisible();
  await expect(owned).not.toBeChecked();
  await owned.check();
  await expect(page.getByText("Найдено ИС: 1 из 2")).toBeVisible();
  await owned.uncheck();
  await expect(page.getByText("Найдено ИС: 2 из 2")).toBeVisible();
});

test("US-F01-04: строки, числовой столбец, сортировка, страницы и размер", async ({ page }) => {
  await login(page);
  await mockRegistry(page, params => {
    const limit = Number(params.get("limit")), offset = Number(params.get("offset"));
    return { items: Array.from({ length: Math.min(limit, 55 - offset) }, (_, index) => ({ ...systems[index % 2], id: `${offset + index}`, name: `${systems[index % 2].name} ${offset + index}` })), total: 55, registry_total: 55, limit, offset };
  });
  await page.goto("/information-systems");
  await expect(page.getByText("Показано 1–50 из 55")).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Наименование" })).toHaveAttribute("aria-sort", "ascending");
  await expect(page.getByRole("cell", { name: "0", exact: true }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "Выведена из эксплуатации" }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Предыдущая страница" })).toBeDisabled();
  await page.getByRole("button", { name: "Следующая страница" }).click();
  await expect(page.getByText("Показано 51–55 из 55")).toBeVisible();
  await expect(page.getByRole("button", { name: "Следующая страница" })).toBeDisabled();
  const sorted = page.waitForRequest(request => new URL(request.url()).searchParams.get("sort_by") === "ci_count");
  await page.getByRole("button", { name: "Количество CI" }).click();
  expect(new URL((await sorted).url()).searchParams.get("offset")).toBe("0");
  await expect(page.getByText("Показано 1–50 из 55")).toBeVisible();
  await page.getByRole("button", { name: "Количество CI" }).click();
  await expect(page.getByRole("columnheader", { name: "Количество CI" })).toHaveAttribute("aria-sort", "descending");
  await page.getByLabel("На странице").selectOption("25");
  await expect(page.getByText("Показано 1–25 из 55")).toBeVisible();
  await page.getByRole("button", { name: "Следующая страница" }).click();
  await expect(page.getByText("Показано 26–50 из 55")).toBeVisible();
  await page.getByRole("button", { name: "Предыдущая страница" }).click();
  await expect(page.getByText("Показано 1–25 из 55")).toBeVisible();
  await page.getByLabel("На странице").selectOption("100");
  await expect(page.getByText("Показано 1–55 из 55")).toBeVisible();
  await page.getByLabel("На странице").selectOption("25");
  await page.getByRole("button", { name: "Следующая страница" }).click();
  await expect(page.getByText("Показано 26–50 из 55")).toBeVisible();
  await page.getByLabel("Поиск ИС").fill("Биллинг");
  await expect(page.getByText("Показано 1–25 из 55")).toBeVisible();
  await page.getByRole("button", { name: "Следующая страница" }).click();
  await page.getByRole("textbox", { name: "Вид ИС", exact: true }).click();
  await page.getByRole("option", { name: "Прикладная" }).click();
  await expect(page.getByText("Показано 1–25 из 55")).toBeVisible();
});

test("US-F01-04 AC-07: загрузка, ошибка, повтор и пустой реестр", async ({ page }) => {
  await login(page);
  let failRequest = true;
  await page.route("**/api/v1/information-systems?*", async route => {
    if (failRequest) {
      await new Promise(resolve => setTimeout(resolve, 400));
      await route.fulfill({ status: 503 });
    } else {
      await route.fulfill({ json: { items: [], total: 0, registry_total: 0, limit: 50, offset: 0 } });
    }
  });
  await page.goto("/information-systems");
  await expect(page.getByText("Загрузка реестра ИС…")).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("Не удалось загрузить реестр ИС");
  failRequest = false;
  await page.getByRole("button", { name: "Повторить" }).click();
  await expect(page.getByText("В реестре пока нет информационных систем.")).toBeVisible();
  await expect(page.getByText("Найдено ИС: 0 из 0")).toBeVisible();
});

test("мобильная навигация и локальная прокрутка таблицы ИС", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page);
  await mockRegistry(page);
  await page.goto("/cis");
  const menu = page.getByRole("button", { name: "Меню" });
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  await menu.click();
  await expect(menu).toHaveAttribute("aria-expanded", "true");
  await page.getByRole("link", { name: "Информационные системы" }).click();
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("heading", { name: "Информационные системы" })).toBeVisible();
  const table = page.getByLabel("Таблица реестра ИС");
  await expect(table).toBeVisible();
  expect(await table.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
