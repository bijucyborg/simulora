import { type Browser, expect, type Page, test } from "@playwright/test";

const shots = process.env.SHOTS;
const shot = async (page: Page, name: string) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: true }); };

/** Invites someone on the members page and opens the link in a browser of their own. */
async function join(admin: Page, browser: Browser, role: string) {
  await admin.goto("/#/members");
  await admin.getByRole("radio", { name: new RegExp(`^${role}`) }).check();
  await admin.getByRole("button", { name: "Create invitation link" }).click();
  const link = await admin.getByRole("textbox", { name: "Link" }).inputValue();
  const page = await (await browser.newContext({ storageState: { cookies: [], origins: [] } })).newPage();
  await page.goto(link);
  await expect(page.getByText(`You are invited as ${role}`)).toBeVisible();
  if (role === "Viewer") await shot(page, "join");
  const email = `${role.toLowerCase()}-${Date.now()}@example.org`;
  await page.getByLabel("Your name").fill(`Test ${role}`);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill("a long enough password");
  await page.getByRole("button", { name: "Create account and join" }).click();
  await expect(page.getByRole("link", { name: new RegExp(`Test ${role}`) })).toBeVisible();
  return { page, email };
}

test("sign in, wrong password, sign out", async ({ browser }) => {
  const page = await (await browser.newContext({ storageState: { cookies: [], origins: [] } })).newPage();
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByLabel("Email").fill("admin@example.org");
  await page.getByLabel("Password").fill("not this one");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("The email or password is not right.");
  await shot(page, "sign-in");
  await page.getByLabel("Password").fill("only for browser tests");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: /Test Admin/ }).click();
  await shot(page, "account");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("each role sees what it can use", async ({ page, browser }) => {
  await page.goto("/");
  await page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: /load|freight|container/i }) }).getByRole("button", { name: "Open example" }).click();
  await expect(page.locator(".answer")).toBeVisible({ timeout: 700_000 });
  const plan = page.url();

  const viewer = await join(page, browser, "Viewer");
  await shot(page, "members");
  await expect(viewer.page.getByRole("button", { name: "New plan" })).toHaveCount(0);
  await expect(viewer.page.getByRole("link", { name: /AI model|Members/ })).toHaveCount(0);
  await viewer.page.goto(plan);
  await expect(viewer.page.locator(".answer")).toBeVisible();
  await expect(viewer.page.getByRole("link", { name: "Download Excel" })).toBeVisible();
  await expect(viewer.page.getByRole("textbox", { name: /message|ask/i })).toHaveCount(0);
  await viewer.page.getByRole("button", { name: "What it assumes" }).click();
  await viewer.page.locator(".assumptions summary, details summary").first().click();
  await expect(viewer.page.locator("fieldset input").first()).toBeDisabled();
  await shot(viewer.page, "viewer");

  const integrator = await join(page, browser, "Integrator");
  await integrator.page.getByRole("link", { name: /Your systems/ }).first().click();
  await expect(integrator.page.getByRole("button", { name: /^(Connect|Change)/ }).first()).toBeVisible();

  const planner = await join(page, browser, "Planner");
  await expect(planner.page.getByRole("button", { name: "New plan" })).toBeVisible();
  await planner.page.getByRole("link", { name: /Your systems/ }).first().click();
  await expect(planner.page.getByText("Only Integrators and Admins can connect or change systems.")).toBeVisible();

  // Taking somebody out closes the workspace for them at once.
  await page.reload();
  await page.getByRole("listitem").filter({ hasText: viewer.email }).getByRole("button", { name: /^Remove/ }).click();
  await page.getByRole("button", { name: "Yes, remove" }).click();
  await expect(page.getByText(viewer.email)).toHaveCount(0);
  await viewer.page.reload();
  await expect(viewer.page.getByRole("heading", { name: "You cannot open this workspace" })).toBeVisible();
});

test("a second workspace starts empty", async ({ page }) => {
  const name = `Site ${Date.now()}`;
  await page.goto("/");
  await page.getByRole("link", { name: "New team workspace" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await page.getByRole("button", { name: "New plan" }).click();
  await expect(page.getByRole("heading", { name: "What do you need to plan?" })).toBeVisible();
  await expect(page.locator("a[href*='/c/']")).toHaveCount(0);
  await shot(page, "second-workspace");
  await page.getByRole("link", { name: /Members/ }).click();
  await page.getByText("Rename or delete").click();
  await page.getByLabel(/^Type/).fill(name);
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.locator(".which")).toContainText("Team workspace");
});

test("the personal workspace is only for its owner", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Workspace").selectOption({ label: "Personal (only you)" });
  await expect(page.getByRole("link", { name: /AI model/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Members/ })).toHaveCount(0);
  await page.getByRole("link", { name: /Test Admin/ }).click();
  await expect(page.getByText("Nobody else can open it.")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Leave/ })).toHaveCount(0);
  await shot(page, "personal");
});
