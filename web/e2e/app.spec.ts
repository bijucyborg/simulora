import { readFileSync } from "node:fs";
import { expect, type Page, test } from "@playwright/test";

const shots = process.env.SHOTS;
const shot = async (page: Page, name: string) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png` }); };
const PLANNED = { timeout: 700_000 };

test.beforeEach(({ page }) => {
  page.on("pageerror", (e) => { throw e; });
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) throw new Error(m.text()); });
});

async function example(page: Page, title: RegExp) {
  await page.goto("/");
  await page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: title }) }).getByRole("button", { name: "Open example" }).click();
  await expect(page.locator(".answer")).toBeVisible(PLANNED);
}

test("shift planning: plan, change an assumption, compare, export", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "What do you need to plan?" })).toBeVisible();
  await shot(page, "start");
  await example(page, /shift/i);
  await expect(page.getByRole("region", { name: "Roster" })).toBeVisible();
  await page.waitForTimeout(300);
  await shot(page, "shift");
  await page.getByRole("button", { name: "By station" }).click();
  await shot(page, "stations");

  await page.getByRole("button", { name: "How it was worked out" }).click();
  await expect(page.getByRole("link", { name: "OR-Tools" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "The simulation chose the plan" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "The result was tested" })).toBeVisible();
  await page.getByRole("button", { name: "Check it again now" }).click();
  await expect(page.getByText(/simulated runs gave exactly the same result/)).toBeVisible(PLANNED);
  await shot(page, "method");
  await page.getByRole("button", { name: "Show the raw record" }).click();
  const call = page.locator(".raw details").filter({ hasText: "Then the lowest labour cost" });
  await call.locator("summary").click();
  await expect(call.getByLabel("Log printed by OR-Tools")).toContainText("CpSolverResponse");
  await page.locator(".raw summary").first().scrollIntoViewIfNeeded();
  await shot(page, "raw-run");
  const record = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download as JSON" }).click();
  expect(JSON.parse(readFileSync((await (await record).path())!, "utf8")).solver_calls.length).toBeGreaterThan(1);
  await page.getByRole("button", { name: "Make this plan again and compare" }).click();
  await expect(page.getByText(/^Identical\./)).toBeVisible({ timeout: 700_000 });

  await page.getByRole("button", { name: "What it assumes" }).click();
  const quantity = page.getByLabel(/Kits$/).first();
  const before = Number(await quantity.inputValue());
  await quantity.fill("1.5");
  await expect(page.getByText("Enter a whole number.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Plan with these changes" })).toBeDisabled();
  await quantity.fill(String(Math.round(before / 2)));
  await shot(page, "assumptions");
  await page.getByRole("button", { name: "Plan with these changes" }).click();
  await expect(page.getByRole("button", { name: /version 2/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".answer")).toBeVisible(PLANNED);

  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("rowheader", { name: "Labour cost" })).toBeVisible();
  await shot(page, "compare");
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Excel" }).click();
  expect(readFileSync((await (await download).path())!).subarray(0, 2).toString()).toBe("PK");
});

test("load planning: departures, loading steps, one pallet", async ({ page }) => {
  await example(page, /load|freight|container/i);
  await expect(page.locator("canvas")).toBeVisible();
  await page.waitForTimeout(800);
  await shot(page, "load");
  const slider = page.getByRole("slider");
  await slider.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator(".order li[data-later=true]")).toHaveCount(1);
  await page.locator(".scene").scrollIntoViewIfNeeded();
  await shot(page, "loading");
  await page.locator(".order button").first().click();
  await expect(page.getByRole("heading", { name: "On this pallet" })).toBeVisible();
  await page.waitForTimeout(800);
  await shot(page, "pallet");
});

test("small screen shows one part at a time without sideways scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await example(page, /shift/i);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await shot(page, "small-plan");
  await page.getByRole("button", { name: "What it assumes" }).click();
  await shot(page, "small-assumptions");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ask about this plan" })).toBeVisible();
  await shot(page, "small-chat");
});

test("model settings", async ({ page }) => {
  await page.goto("/#/settings");
  await page.getByLabel("Provider").selectOption("compatible");
  await expect(page.getByLabel("Address")).toBeVisible();
  await shot(page, "settings");
});
