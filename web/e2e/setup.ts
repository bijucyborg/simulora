import { execFileSync } from "node:child_process";
import { type FullConfig, request } from "@playwright/test";

const ADMIN = { name: "Test Admin", email: "admin@example.org", password: "only for browser tests" };

/** Signs in as the test admin. On a new installation it creates that account, with the setup code from the log. */
export default async function setup(config: FullConfig) {
  const { baseURL } = config.projects[0].use;
  const api = await request.newContext({ baseURL });
  if ((await (await api.get("/api/session")).json()).setup) {
    const log = execFileSync("docker", ["compose", "logs", "api", "--no-log-prefix"], { cwd: "..", encoding: "utf8" });
    const code = [...log.matchAll(/setup code: (\S+)/g)].at(-1)?.[1];
    if (!(await api.post("/api/setup", { data: { ...ADMIN, code } })).ok()) throw new Error("The first account could not be created.");
  } else if (!(await api.post("/api/sign-in", { data: ADMIN })).ok()) {
    throw new Error(`${baseURL} is already in use by someone else. Run the browser tests against their own installation: see web/CLAUDE.md.`);
  }
  await api.storageState({ path: "test-results/admin.json" });
  await api.dispose();
}
