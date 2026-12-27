// Reads Odoo through Prismatic's connector. Only the data sets below can be read, and nothing can be written:
// the connector itself also has create, update and delete actions, which this service never offers.
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
// By path: the package only exports its wrapper for the Prismatic platform.
const module_ = require("../node_modules/@prismatic-io/components-odoo/dist/index.js");
const { actions } = module_.default ?? module_;

const OPEN = ["state", "in", ["confirmed", "waiting", "assigned", "partially_available"]];
export const DATASETS = {
  company: { model: "res.company", fields: ["name", "currency_id"] },
  outgoing: { model: "stock.move", domain: [["picking_code", "=", "outgoing"], OPEN],
    fields: ["product_id", "product_uom_qty", "date", "date_deadline", "origin", "picking_id"] },
  incoming: { model: "stock.move", domain: [["picking_code", "=", "incoming"], OPEN],
    fields: ["product_id", "product_uom_qty", "date"] },
  deliveries: { model: "stock.picking", domain: [["picking_type_code", "=", "outgoing"], OPEN],
    fields: ["name", "partner_id"] },
  partners: { model: "res.partner", fields: ["name", "ref"], domain: [["ref", "!=", false]] },
  products: { model: "product.product", fields: ["name", "default_code", "weight", "qty_available", "product_tmpl_id"] },
  boms: { model: "mrp.bom", fields: ["product_tmpl_id", "product_id", "product_qty", "type", "sequence"] },
  bom_lines: { model: "mrp.bom.line", fields: ["bom_id", "product_id", "product_qty"] },
  operations: { model: "mrp.routing.workcenter", fields: ["bom_id", "name", "workcenter_id", "sequence", "time_cycle_manual"] },
  workcenters: { model: "mrp.workcenter", fields: ["name", "code"] },
  packagings: { model: "product.packaging", fields: ["product_id", "name", "qty", "package_type_id"] },
  package_types: { model: "stock.package.type",
    fields: ["name", "packaging_length", "width", "height", "base_weight", "max_weight"] },
};
const PAGE = 1000;
const LIMIT = 50_000;

const quiet = Object.fromEntries(["trace", "debug", "info", "log", "warn", "error", "metric"].map((k) => [k, () => {}]));
const context = {
  logger: quiet, debug: { enabled: false }, configVars: {}, instanceState: {}, executionState: {}, crossFlowState: {},
  integrationState: {},
};

function connect({ url, database, username, password }) {
  const u = new URL(url);
  const fields = { baseUrl: `${u.protocol}//${u.hostname}`, port: u.port || (u.protocol === "https:" ? "443" : "80"), db: database };
  return username
    ? { key: "odooBasicAuth", configVarKey: "odoo", fields: { ...fields, username, password } }
    : { key: "odooApiKey", configVarKey: "odoo", fields: { ...fields, apiKey: password } };
}

async function page(connection, { model, fields, domain = [] }, offset) {
  const query = { fields, limit: PAGE, offset, order: "id" };
  if (connection.key === "odooBasicAuth")
    return (await actions.rawRequest.perform(context, {
      connection, pagination: {}, model, method: "search_read", parameters: [[domain], query],
    })).data;
  const { data } = await actions.rawHttpRequest.perform(context, {
    connection, pagination: {}, url: `/json/2/${model}/search_read`, method: "POST",
    data: JSON.stringify({ domain, ...query }), headers: [{ key: "Content-Type", value: "application/json" }],
    queryParams: [], responseType: "json",
  });
  return data;
}

export async function read(settings, dataset) {
  const connection = connect(settings);
  const rows = [];
  for (;;) {
    const got = await page(connection, DATASETS[dataset], rows.length);
    rows.push(...got);
    if (got.length < PAGE) return rows;
    if (rows.length >= LIMIT) throw Object.assign(new Error(), { problem: "too_much" });
  }
}

// --- Finding out what a system holds, instead of knowing it beforehand. Reading only.

const NAME = /^[a-z][a-z0-9_.]{0,100}$/;
const NOISE = /^(message_|activity_|website_|rating_|access_|my_activity|has_message|__last_update|display_name$)/;
const HIDDEN = /^(ir\.(?!model$)|res\.users|res\.config|auth|base|bus\.|mail\.|iap|sms\.|web|onboarding|digest)/;

async function ask(settings, model, method, args = [], options = {}) {
  const connection = connect(settings);
  if (connection.key === "odooBasicAuth")
    return (await actions.rawRequest.perform(context, { connection, pagination: {}, model, method, parameters: [args, options] })).data;
  // The newer interface takes named arguments only.
  const named = { search_read: ["domain"], search_count: ["domain"], fields_get: ["allfields"] }[method];
  const body = Object.fromEntries(args.map((a, i) => [named[i], a]));
  return (await actions.rawHttpRequest.perform(context, {
    connection, pagination: {}, url: `/json/2/${model}/${method}`, method: "POST", data: JSON.stringify({ ...body, ...options }),
    headers: [{ key: "Content-Type", value: "application/json" }], queryParams: [], responseType: "json",
  })).data;
}

function allowed(model) {
  if (!NAME.test(model ?? "") || HIDDEN.test(model)) throw Object.assign(new Error(), { problem: "not_allowed" });
  return model;
}

export async function collections(settings) {
  const found = await ask(settings, "ir.model", "search_read", [[["transient", "=", false]]], { fields: ["model", "name"] });
  return found.filter((x) => !HIDDEN.test(x.model)).map((x) => ({ id: x.model, label: x.name }));
}

export const count = (settings, { collection }) => ask(settings, allowed(collection), "search_count", [[]]);

const about = (settings, collection) =>
  ask(settings, allowed(collection), "fields_get", [[]], { attributes: ["string", "type", "relation"] });

const readable = ([name, f]) => !NOISE.test(name) && !["binary", "html", "properties", "properties_definition"].includes(f.type);

export async function fields(settings, { collection }) {
  return Object.entries(await about(settings, collection)).filter(readable)
    .map(([name, f]) => ({ name, label: f.string, type: f.type, links_to: f.relation ?? "" }));
}

// Odoo writes "no value" as false, links as [id, name] and moments in UTC without saying so.
function plain(value, type) {
  if (value === false && type !== "boolean") return null;
  if (type === "many2one") return Array.isArray(value) ? { id: value[0], name: value[1] } : null;
  if (type === "datetime") return `${String(value).replace(" ", "T")}Z`;
  return value;
}

export async function rows(settings, { collection, fields: wanted, limit }) {
  const known = await about(settings, collection);
  const names = (wanted ?? Object.entries(known).filter(readable).map(([n]) => n)).filter((n) => Object.hasOwn(known, n));
  const most = Math.min(Number(limit) || LIMIT, LIMIT);
  const out = [];
  while (out.length < most) {
    const got = await ask(settings, collection, "search_read", [[]],
      { fields: names, limit: Math.min(PAGE, most - out.length), offset: out.length, order: "id" });
    out.push(...got.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, plain(v, known[k]?.type)]))));
    if (got.length < PAGE) return out;
  }
  if (most === LIMIT) throw Object.assign(new Error(), { problem: "too_much" });
  return out;
}
