// Spike: call the Odoo connector's plain `perform` functions with no Prismatic platform.
// usage: node read-odoo.mjs <basic|apikey> <baseUrl> <db> <userOrKey> [password]
import { createRequire } from "node:module";
import { performance } from "node:perf_hooks";
const require = createRequire(import.meta.url);
const mod = require("../node_modules/@prismatic-io/components-odoo/dist/index.js");
const odoo = mod.default ?? mod;

const [mode, baseUrl, db, cred, password] = process.argv.slice(2);
const u = new URL(baseUrl);
const connection = {
  key: mode === "apikey" ? "odooApiKey" : "odooBasicAuth",
  configVarKey: "odoo",
  fields: mode === "apikey"
    ? { baseUrl: `${u.protocol}//${u.hostname}`, port: u.port, db, apiKey: cred }
    : { baseUrl: `${u.protocol}//${u.hostname}`, port: u.port, db, username: cred, password },
};
const log = Object.fromEntries(["trace", "debug", "info", "log", "warn", "error", "metric"].map(k => [k, () => {}]));
const context = { logger: log, debug: { enabled: false }, configVars: {}, instanceState: {}, executionState: {}, crossFlowState: {}, integrationState: {} };
const call = async (name, params) => {
  const t = performance.now();
  const { data } = await odoo.actions[name].perform(context, { connection, pagination: {}, ...params });
  return { rows: data, ms: Math.round(performance.now() - t) };
};

process.on("uncaughtException", e => { console.log("CRASH", String(e?.message ?? e).slice(0, 300)); process.exit(2); });
let failed = 0;
const check = (label, ok, detail) => { if (!ok) failed++; console.log(ok ? "PASS" : "FAIL", label, detail); };
// Seed known records (throwaway database only), then read them back.
const STOCK = { "Spike carton A": 120, "Spike carton B": 75, "Spike pallet": 8 };
const existing = (await call("listRecords", { model: "product.product", fetchAll: "true" })).rows.map(r => r.name);
if (!existing.includes("Spike pallet")) {
  const [loc] = (await call("listRecords", { model: "stock.location", fetchAll: "true" })).rows.filter(l => l.usage === "internal");
  const add = async (model, values) => (await call("createRecord", { model, parameters: JSON.stringify(values) })).rows;
  for (const [name, qty] of Object.entries(STOCK)) {
    const product_id = await add("product.product", { name, type: "consu", is_storable: true, weight: 2.5 });
    await add("stock.quant", { product_id, location_id: loc.id, quantity: qty });
  }
}
const products = await call("listRecords", { model: "product.product", fetchAll: "true" });
check("products read", Object.keys(STOCK).every(n => products.rows.some(r => r.name === n && r.weight === 2.5)),
  `${products.rows.length} rows, ${Object.keys(products.rows[0] ?? {}).length} fields, ${products.ms}ms`);
const quants = await call("listRecords", { model: "stock.quant", fetchAll: "true" });
const found = Object.fromEntries(quants.rows.filter(q => q.quantity > 0).map(q => [q.product_id[1], q.quantity]));
check("exact stock quantities", Object.entries(STOCK).every(([n, q]) => found[n] === q), JSON.stringify(found));
const two = await call("listRecords", { model: "product.product", pagination: { limit: "2" } });
check("limit respected", two.rows.length === 2, `${two.rows.length} rows`);
// Column selection: our service fixes the method, so callers can only read.
const fields = ["product_id", "quantity"], domain = [["quantity", ">", 0]];
const picked = mode === "basic"
  ? await call("rawRequest", { model: "stock.quant", method: "search_read", parameters: [[domain], { fields, limit: 5 }] })
  : await call("rawHttpRequest", { url: "/json/2/stock.quant/search_read", method: "POST", data: JSON.stringify({ domain, fields, limit: 5 }), headers: [{ key: "Content-Type", value: "application/json" }], queryParams: [], responseType: "json" });
const cols = picked.rows?.data ?? picked.rows;
check("column selection", cols?.length === Math.min(5, quants.rows.filter(q => q.quantity > 0).length) && Object.keys(cols[0]).length === 3, `${picked.ms}ms ${JSON.stringify(cols?.[0])}`);
let err; try { connection.fields[mode === "apikey" ? "apiKey" : "password"] = "wrong-secret-123"; await call("listRecords", { model: "res.partner", fetchAll: "false" }); } catch (e) { err = e; }
check("bad credentials rejected", !!err, String(err?.message).slice(0, 160));
const { inspect } = await import("node:util");
const dump = inspect(err, { depth: 12, showHidden: true, maxStringLength: null });
check("secret absent from message", !String(err?.message).includes("wrong-secret-123"), "");
// Informational: a raw error object may carry the secret, so the service must never log or return it whole.
console.log("NOTE raw error object contains the secret:", dump.includes("wrong-secret-123"));
process.exit(failed ? 1 : 0);
