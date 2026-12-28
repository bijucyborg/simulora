import { execFileSync } from "node:child_process";
import { expect, type Page, test } from "@playwright/test";

// Needs the example systems: docker compose -f compose.yaml -f compose.demo.yaml up -d --build
const FIRST = "00000000-0000-0000-0000-000000000001"; // the workspace the examples are connected to
const shots = process.env.SHOTS;
const shot = async (page: Page, name: string) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png` }); };
// This test changes stock. It must never guess the port, or it changes the ERP of another installation.
const ERP_PORT = process.env.DEMO_ERP_PORT;
const PLANNED = { timeout: 240_000 };

/** Someone in purchasing gets more building blocks into the ERP. */
function stockBlocks(quantity: number) {
  execFileSync("python3", ["-c", `
import xmlrpc.client as x
m = x.ServerProxy("http://127.0.0.1:${ERP_PORT}/xmlrpc/2/object")
do = lambda *a: m.execute_kw("erp", 2, "admin", *a)
[q] = do("stock.quant", "search", [[("product_id.default_code", "=", "BLOCKS"), ("location_id.usage", "=", "internal")]])
do("stock.quant", "write", [[q], {"quantity": ${quantity}}])`]);
}

test.beforeEach(async ({ request }) => {
  if (!ERP_PORT) throw new Error("Set DEMO_ERP_PORT to the port of the example ERP of the installation under test.");
  test.skip((await (await request.get(`/api/workspaces/${FIRST}/systems`)).json()).length < 3, "the example systems are not connected");
});

test("shifts from ERP and workforce planner, then read again after a delivery", async ({ page }) => {
  stockBlocks(150);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Plan the shifts" })).toBeVisible();
  await shot(page, "sys-start");
  await page.getByRole("button", { name: "Plan the shifts" }).click();
  await expect(page.locator(".answer")).toHaveText("30 kits will not be finished in time.", PLANNED);
  await expect(page.getByText(/30 more Building block sets needed by Thursday/)).toBeVisible();
  await page.locator(".origin summary").click();
  await expect(page.getByText(/Water container pack/)).toBeVisible();
  await shot(page, "sys-shift");
  await page.getByRole("button", { name: "What it assumes" }).click();
  await page.getByText("Parts in stock").click();
  await page.getByRole("heading", { name: "Soap bars" }).scrollIntoViewIfNeeded();
  await shot(page, "sys-parts");

  stockBlocks(180);
  try {
    await page.locator(".origin").getByRole("button").click();
    await expect(page.locator(".versions button")).toHaveCount(2, { timeout: 30_000 });
    await expect(page.locator(".answer")).toHaveText("Every order can be finished in time.", PLANNED);
    await page.getByRole("button", { name: "Compare" }).click();
    await expect(page.getByRole("rowheader", { name: "Kits not finished in time" })).toBeVisible();
    await shot(page, "sys-compare");
  } finally {
    stockBlocks(150);
  }
});

test("shipments from ERP and TMS", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Plan the shipments" }).click();
  await expect(page.locator(".answer")).toHaveText("Everything can be shipped in time.", PLANNED);
  await expect(page.getByRole("cell", { name: "Highland rail, Saturday" })).toBeVisible();
  await shot(page, "sys-load");
});

test("systems page: test a connection, refuse a wrong key", async ({ page }) => {
  await page.goto("/#/systems");
  await page.getByRole("button", { name: "Change Example ERP (Odoo)" }).click();
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByText("It works. Company: Example relief warehouse.")).toBeVisible({ timeout: 30_000 });
  await shot(page, "sys-page");
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Change Example TMS" }).click();
  await page.getByLabel("Key").fill("wrong");
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByText(/refused the sign-in/)).toBeVisible({ timeout: 30_000 });
  await page.getByText("What the system calls things").click();
  await shot(page, "sys-mapping");
});
