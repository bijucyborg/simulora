import { expect, type Page, test } from "@playwright/test";

// The first test needs the example systems. The chat is played back here, so no AI model is needed.
const FIRST = "00000000-0000-0000-0000-000000000001";
const shots = process.env.SHOTS;
const shot = async (page: Page, name: string) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true }); };
const CSV = { name: "Our team.csv", mimeType: "text/csv", buffer: Buffer.from("Nr,Name\n1,Person A\n2,Person B\n") };

test.beforeEach(({ page }) => { page.on("pageerror", (e) => { throw e; }); });

test("choose what may be read, then connect a service that is not known", async ({ page, request }) => {
  test.skip((await (await request.get(`/api/workspaces/${FIRST}/systems`)).json()).length < 3, "the example systems are not connected");
  await page.goto("/#/systems");
  const erp = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: "Example ERP (Odoo)" }) });
  await expect(erp.getByText(/The assistant may read \d+ kinds of records/)).toBeVisible();
  await erp.getByRole("button", { name: /What may be read/ }).click();
  await expect(page.getByRole("heading", { name: "What may be read from Example ERP (Odoo)?" })).toBeVisible();
  await page.getByLabel("Search").fill("sales order");
  await expect(page.getByRole("checkbox", { name: /sale\.order$/ })).toBeChecked({ timeout: 30_000 });
  await shot(page, "conn-readable");
  await page.getByRole("button", { name: "Later" }).click();

  await page.getByRole("button", { name: "Connect a system" }).click();
  await page.getByRole("combobox", { name: /^System/ }).selectOption("rest");
  const name = `Rota ${Date.now()}`;
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Address", { exact: true }).fill("http://example-systems:8200/workforce");
  await page.locator("input[type=password]").fill("demo-workforce-key");
  await page.getByText("If it does not describe itself").click();
  await page.getByLabel("Address of the description").fill("/openapi.json");
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.locator(".good")).toBeVisible({ timeout: 30_000 });
  await shot(page, "conn-form");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: `What may be read from ${name}?` })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Allow these" }).click();
  const made = page.getByRole("listitem").filter({ hasText: name });
  await expect(made.getByText(/The assistant may read/)).toBeVisible();
  await made.getByRole("button", { name: /^Disconnect/ }).click();
  await made.getByRole("button", { name: "Yes, disconnect" }).click();
  await expect(page.getByText(name)).toHaveCount(0);
});

test("bring a file into the chat and check what was understood", async ({ page }) => {
  const id = "11111111-1111-1111-1111-111111111111";
  const messages: object[] = [];
  const answers = [
    { text: "I need your list of people. Where is it?", choices: [], connect: true },
    { text: "Is this right?", choices: ["Yes", "No"], found: ["2 people"], steps: ["Who can work: from Our team.csv in Our team.csv."] },
  ];
  await page.route("**/conversations", (r) => (r.request().method() === "POST" ? r.fulfill({ json: { id } }) : r.continue()));
  await page.route(`**/conversations/${id}`, (r) => r.fulfill({ json: { id, messages } }));
  await page.route(`**/conversations/${id}/scenarios`, (r) => r.fulfill({ json: [] }));
  await page.route(`**/conversations/${id}/messages`, (r) => {
    const answer = { role: "assistant", assumed: [], unverified_numbers: [], ...answers.shift()! };
    messages.push({ role: "user", text: r.request().postDataJSON().text }, answer);
    return r.fulfill({ contentType: "text/event-stream", body: `event: answer\ndata: ${JSON.stringify(answer)}\n\n` });
  });
  await page.route("**/model", (r) => r.fulfill({ json: { configured: true, choice: { provider: "google", model: "x" }, has_key: true } }));
  await page.goto("/");
  await page.getByRole("textbox").first().fill("Who works next week?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("An Excel or CSV file is enough to start.")).toBeVisible();
  await expect(page.locator(".card").getByRole("button", { name: "Connect a system" })).toBeVisible();
  await shot(page, "conn-card");
  await page.locator(".card input[type=file]").setInputFiles(CSV);
  await expect(page.getByText("I uploaded Our team.csv.")).toBeVisible();
  await expect(page.getByText("What I found")).toBeVisible();
  await page.getByText("Under the hood").click();
  await expect(page.getByText("Who can work: from Our team.csv")).toBeVisible();
  await shot(page, "conn-found");

  await page.goto("/#/systems");
  const file = page.getByRole("listitem").filter({ hasText: "Our team.csv" });
  await file.getByRole("button", { name: /^Remove/ }).click();
  await file.getByRole("button", { name: "Yes, remove" }).click();
  await expect(page.getByRole("heading", { name: "Our team.csv" })).toHaveCount(0);
});
