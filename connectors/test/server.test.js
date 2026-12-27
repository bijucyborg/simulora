import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { DATASETS } from "../src/odoo.js";
import { explain, server } from "../src/server.js";

let base;
before(() => new Promise((done) => server.listen(0, "127.0.0.1", () => { base = `http://127.0.0.1:${server.address().port}`; done(); })));
after(() => server.close());
const ask = async (body) => {
  const r = await fetch(`${base}/read`, { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) });
  return [r.status, await r.json()];
};

test("only listed data sets can be read", async () => {
  for (const dataset of ["res.users", "createRecord", "constructor", "__proto__", undefined])
    assert.deepEqual(await ask({ connector: "odoo", dataset, settings: {} }), [400, { problem: "not_allowed" }]);
  assert.deepEqual(await ask({ connector: "toString", dataset: "company" }), [400, { problem: "not_allowed" }]);
  assert.deepEqual(await ask("{"), [400, { problem: "invalid" }]);
});

test("a failed sign-in or address says nothing about the password", async () => {
  const [status, content] = await ask({ connector: "odoo", dataset: "company",
    settings: { url: "http://127.0.0.1:1", database: "d", username: "u", password: "hush-123" } });
  assert.equal(status, 502);
  assert.deepEqual(content, { problem: "unreachable" });
});

test("errors become fixed words", () => {
  assert.equal(explain(new Error("Access Denied for hush-123")), "sign_in");
  assert.equal(explain(new Error("hush-123")), "failed");
  assert.equal(explain(undefined), "failed");
});

test("no data set can hold a password or pay", () => {
  const all = JSON.stringify(DATASETS);
  for (const word of ["res.users", "hr.", "password", "account."]) assert.ok(!all.includes(word), word);
});

test("discovery refuses hidden and invented record types before contacting the system", async () => {
  const odoo = await import("../src/odoo.js");
  const settings = { url: "http://127.0.0.1:9", database: "d", username: "u", password: "secret" };
  for (const collection of ["ir.config_parameter", "res.users", "mail.message", "sale.order; DROP", "", undefined])
    for (const action of ["count", "fields", "rows"])
      await assert.rejects(async () => odoo[action](settings, { collection }), { problem: "not_allowed" });
});
