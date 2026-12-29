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

test("every call behind an answer can be read", async ({ page }) => {
  const id = "22222222-2222-2222-2222-222222222222", at = "2027-01-04T09:00:00.000+00:00";
  const how = { steps: [{ did: "Made a plan", by: "OR-Tools", seconds: 3, run_id: null, corrected: false }], numbers_checked: 1, model: "x", model_calls: 2, tokens: 30, recorded: true };
  await page.route(`**/conversations/${id}`, (r) => r.fulfill({ json: { id, messages: [
    { role: "user", text: "Plan it" }, { role: "assistant", text: "Done.", how }] } }));
  await page.route(`**/conversations/${id}/scenarios`, (r) => r.fulfill({ json: [] }));
  await page.route(`**/conversations/${id}/answers/1/record`, (r) => r.fulfill({ json: { calls: [
    { kind: "instructions", at, text: "You help people plan.", tools: ["run_plan", "ask_user"] },
    { kind: "model", at, seconds: 1.2, tokens_in: 20, tokens_out: 5, asked_for: ["run_plan"], wrote: "" },
    { kind: "tool", at, seconds: 3, tool: "run_plan", by: "OR-Tools", input: { scenario_id: "abc" }, output: { figures: [{ label: "Labour cost", value: "10 EUR" }] }, refused: false, run_id: "r-1" },
    { kind: "model", at, seconds: 0.8, tokens_in: 30, tokens_out: 4, asked_for: [], wrote: "Done." }] } }));
  await page.goto(`/#/c/${id}`);
  await page.getByText("How I got this answer").click();
  await page.getByRole("button", { name: "Show every call" }).click();
  await page.locator(".raw summary").filter({ hasText: "ran run_plan" }).click();
  await expect(page.getByLabel("Arguments from the AI model")).toContainText('"scenario_id": "abc"');
  await expect(page.getByLabel("Result from the software")).toContainText("Labour cost");
  await shot(page, "raw-answer");
});
