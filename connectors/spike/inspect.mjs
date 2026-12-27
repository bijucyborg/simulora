import mod from "@prismatic-io/components-odoo";
const c = mod.default ?? mod;
console.log("top-level keys:", Object.keys(c));
for (const k of ["actions", "connections", "dataSources"]) {
  const v = c[k]; if (!v) continue;
  console.log(k + ":", Array.isArray(v) ? v.map(x => x.key) : Object.keys(v));
}
const a = c.actions?.listRecords;
if (a) console.log("listRecords:", typeof a, a.perform ? "has perform" : "", JSON.stringify(a.inputs ?? null)?.slice(0, 1500));
