// Internal service: reads allowlisted data sets from business systems. Never reachable from outside the stack.
// A raw connector error may contain the password, so errors are only ever passed on as one of a few fixed words.
import { createServer } from "node:http";
import * as odoo from "./odoo.js";

const CONNECTORS = { odoo };
const SECONDS = Number(process.env.READ_SECONDS ?? 60);

export function explain(error) {
  if (error?.problem) return error.problem;
  const text = `${error?.code ?? ""} ${error?.cause?.code ?? ""} ${error?.message ?? ""}`;
  if (/ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|EHOSTUNREACH|ETIMEDOUT|CERT|certificate/i.test(text)) return "unreachable";
  if (/auth|credential|password|denied|401|403/i.test(text)) return "sign_in";
  if (/database .* does not exist/i.test(text)) return "database";
  return "failed";
}

async function body(request) {
  let text = "";
  for await (const part of request) {
    text += part;
    if (text.length > 100_000) throw new Error("too large");
  }
  return JSON.parse(text);
}

async function answer(request) {
  if (request.method === "GET" && request.url === "/health") return [200, { status: "ok" }];
  if (request.method !== "POST" || request.url !== "/read") return [404, { problem: "unknown" }];
  let input;
  try {
    input = await body(request);
  } catch {
    return [400, { problem: "invalid" }];
  }
  const connector = Object.hasOwn(CONNECTORS, input.connector) ? CONNECTORS[input.connector] : null;
  if (!connector || !Object.hasOwn(connector.DATASETS, input.dataset)) return [400, { problem: "not_allowed" }];
  let timer;
  try {
    const late = new Promise((_, reject) => {
      timer = setTimeout(() => reject(Object.assign(new Error(), { problem: "unreachable" })), SECONDS * 1000);
    });
    return [200, { rows: await Promise.race([connector.read(input.settings ?? {}, input.dataset), late]) }];
  } catch (error) {
    return [502, { problem: explain(error) }];
  } finally {
    clearTimeout(timer);
  }
}

export const server = createServer(async (request, response) => {
  const [status, content] = await answer(request);
  response.writeHead(status, { "Content-Type": "application/json" });
  response.end(JSON.stringify(content));
});

// Anything unexpected ends the process without printing what it holds; the container starts it again.
for (const event of ["uncaughtException", "unhandledRejection"])
  process.on(event, () => { console.error("Stopped after an unexpected error."); process.exit(1); });

if (process.argv[1] === import.meta.filename) server.listen(Number(process.env.PORT ?? 8100), () => console.log("Ready"));
