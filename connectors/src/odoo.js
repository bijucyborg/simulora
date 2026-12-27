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
