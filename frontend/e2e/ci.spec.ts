import { expect, test, type Page } from "@playwright/test";

const AUTHORITY = "https://sso.test/realms/cmdb";
const IS = "ad1a7c8e-ea1b-487e-8780-d0fdf1ca0044";
const ID = "ad1a7c8e-ea1b-487e-8780-d0fdf1ca0045";
const DATE = "2026-12-22T12:00:00Z";
const TYPES = [
  { id: 1, code: "information_system", name: "Информационная система", attribute_schema: { properties: {} } },
  { id: 2, code: "vm", name: "Виртуальная машина", attribute_schema: { properties: { ip: {type:"string",title:"IP-адрес"} }, required:["ip"] } },
];
const SYSTEM = { id:IS,type_id:1,name:"Биллинг",code:"BILL",attributes:{code:"BILL"},status:"active" };
const seed = { id:ID,type_id:2,is_id:IS,name:"node.example",status:"active",itsm_key:"ITSM-1",owner:"alice",description:"Описание",tags:[],attributes:{ip:"192.0.2.1"},created_at:DATE,created_by:"alice",updated_at:DATE,updated_by:"alice",deleted_at:undefined as string|undefined };

async function mock(page:Page,role:"viewer"|"admin") {
  await page.route(`${AUTHORITY}/**`,route=>route.fulfill({status:404,body:""}));
  const user={access_token:"test-token",token_type:"Bearer",scope:"openid profile",profile:{sub:role,preferred_username:role},expires_at:Math.floor(Date.now()/1000)+3600};
  await page.addInitScript(([key,value])=>sessionStorage.setItem(key,value),[`oidc.user:${AUTHORITY}:cmdb-ui`,JSON.stringify(user)]);
  let item={...seed};
  let conflict=true;
  await page.route("**/api/v1/**",async route=>{
    const request=route.request();
    const url=new URL(request.url());
    const path=url.pathname.replace("/api/v1","");
    const method=request.method();
    if(path==="/me") return route.fulfill({json:{username:role,role}});
    if(path==="/ci-types") return route.fulfill({json:TYPES});
    if(path.startsWith("/ci-types/")) return route.fulfill({json:TYPES.find(t=>String(t.id)===path.split("/")[2])});
    if(path==="/information-systems") return route.fulfill({json:{items:[SYSTEM],total:1,registry_total:1,limit:100,offset:0}});
    if(path===`/cis/${IS}`) return route.fulfill({json:SYSTEM});
    if(path==="/cis"&&method==="GET") return route.fulfill({json:{items:[item],total:1,limit:50,offset:0}});
    if(path==="/cis"&&method==="POST") {
      item={...item,...request.postDataJSON()};
      return route.fulfill({status:201,json:item});
    }
    if(path===`/cis/${ID}/history`) return route.fulfill({json:[]});
    if(path===`/cis/${ID}/deleted`) return item.deleted_at?route.fulfill({json:item}):route.fulfill({status:404,json:{}});
    if(path===`/cis/${ID}/restore`) {
      item={...item,...request.postDataJSON(),deleted_at:undefined};
      return route.fulfill({json:{ci:item,restored_relation_ids:[],skipped_relations:[]}});
    }
    if(path===`/cis/${ID}`) {
      if(method==="GET") return item.deleted_at?route.fulfill({status:404,json:{}}):route.fulfill({json:item});
      if(method==="DELETE") { item={...item,deleted_at:DATE};return route.fulfill({status:204}); }
      if(method==="PATCH") {
        if(conflict) {
          conflict=false;
          item={...item,updated_at:"2026-12-22T12:01:00Z",owner:"bob"};
          return route.fulfill({status:409,json:{detail:{code:"ci_conflict",message:"Запись изменена другим пользователем",current:item}}});
        }
        expect(request.postDataJSON().updated_at).toBe(item.updated_at);
        item={...item,...request.postDataJSON()};
        return route.fulfill({json:item});
      }
    }
    return route.fulfill({status:404,json:{}});
  });
}

test("F-08/F-09: режим поиска, карточка, история и возврат viewer",async({page})=>{
  await mock(page,"viewer");
  await page.goto("/cis");
  await expect(page.getByRole("link",{name:"node.example"})).toBeVisible();
  const mode=page.getByRole("textbox",{name:"Режим поиска"});
  await mode.click();
  await page.getByRole("option",{name:"Ключ ITSM"}).click();
  const query=page.waitForRequest(request=>new URL(request.url()).searchParams.get("q")==="ITSM-1");
  await page.getByLabel("Поиск CI").fill("ITSM-1");
  expect(new URL((await query).url()).searchParams.get("search_mode")).toBe("itsm_key");
  await expect(page.getByRole("button",{name:"Создать CI"})).toHaveCount(0);
  await page.getByRole("link",{name:"node.example"}).click();
  await expect(page.getByRole("heading",{name:"node.example"})).toBeVisible();
  await expect(page.getByText("192.0.2.1")).toBeVisible();
  await expect(page.getByRole("button",{name:"Редактировать"})).toHaveCount(0);
  const history=page.waitForRequest(request=>request.url().includes(`/cis/${ID}/history`));
  await page.getByRole("tab",{name:"История"}).click();
  await history;
  await page.getByRole("link",{name:"← Конфигурационные единицы"}).click();
  await expect(page.getByLabel("Поиск CI")).toHaveValue("ITSM-1");
});

test("F-10: создание внутри ИС, конфликт NFR-9, удаление и восстановление",async({page})=>{
  await mock(page,"admin");
  await page.goto(`/cis?is_id=${IS}&create=1`);
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("dialog").getByLabel("Тип CI").click();
  await page.getByRole("option",{name:"Виртуальная машина"}).click();
  await page.getByLabel("DNS-имя").fill("node-created");
  await page.getByLabel("IP-адрес").fill("192.0.2.11");
  await page.getByRole("dialog").getByRole("button",{name:"Создать CI"}).click();
  await expect(page.getByRole("heading",{name:"node-created"})).toBeVisible();
  await page.getByRole("button",{name:"Редактировать"}).click();
  await page.getByLabel("DNS-имя").fill("node-edited");
  await page.getByRole("button",{name:"Сохранить"}).click();
  await expect(page.getByText("Запись изменена другим пользователем")).toBeVisible();
  await page.getByRole("button",{name:"Применить выбор"}).click();
  await expect(page.getByLabel("DNS-имя")).toHaveValue("node-edited");
  await page.getByRole("button",{name:"Сохранить"}).click();
  await expect(page.getByRole("heading",{name:"node-edited"})).toBeVisible();
  await expect(page.getByText("bob",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Удалить CI"}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Удалить CI"}).click();
  await expect(page.getByRole("button",{name:"Восстановить"})).toBeVisible();
  await page.getByRole("button",{name:"Восстановить"}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Восстановить"}).click();
  await expect(page.getByText("CI восстановлен",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Редактировать"})).toBeVisible();
});

test("F-10: редактирование обязательного nullable-числа", async ({ page }) => {
  await mock(page, "admin");
  const type = { ...TYPES[1], attribute_schema: {
    properties: { ip: { type: "string", title: "IP-адрес" }, capacity: { type: ["number", "null"], title: "Ёмкость" } },
    required: ["ip", "capacity"],
  } };
  let item = { ...seed, attributes: { ...seed.attributes, capacity: 2 as number | null } };
  await page.route("**/api/v1/ci-types", route => route.fulfill({ json: [TYPES[0], type] }));
  await page.route("**/api/v1/ci-types/2", route => route.fulfill({ json: type }));
  await page.route(`**/api/v1/cis/${ID}`, async route => {
    if (route.request().method() === "PATCH") item = { ...item, ...route.request().postDataJSON() };
    return route.fulfill({ json: item });
  });
  await page.goto(`/cis/${ID}`);
  await page.getByRole("button", { name: "Редактировать" }).click();
  const capacity = page.getByRole("textbox", { name: "Ёмкость", exact: true });
  await expect(capacity).toHaveValue("2");
  await capacity.fill("3.5");
  const numeric = page.waitForRequest(request => request.method() === "PATCH");
  await page.getByRole("button", { name: "Сохранить" }).click();
  expect((await numeric).postDataJSON().attributes.capacity).toBe(3.5);
  await page.getByRole("button", { name: "Редактировать" }).click();
  await page.getByRole("button", { name: "Задать NULL: Ёмкость" }).click();
  const nullable = page.waitForRequest(request => request.method() === "PATCH");
  await page.getByRole("button", { name: "Сохранить" }).click();
  expect((await nullable).postDataJSON().attributes.capacity).toBeNull();
  await page.getByRole("button", { name: "Редактировать" }).click();
  await expect(page.getByText("NULL (пустое значение)")).toBeVisible();
  await page.getByRole("button", { name: "Ввести значение: Ёмкость" }).click();
  await expect(capacity).toHaveValue("0");
});
