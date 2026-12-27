# Connector findings (`connectors/spike/read-odoo.mjs`)

- Prismatic's `dist/index.js` exposes plain `perform(context, params)` functions and needs no Prismatic platform.
  Its `connections` metadata has the labels and help text for building sign-in forms.
- `pagination: {}` must always be passed.
- `listRecords` returns every column (130 or so in Odoo). To choose columns, call `search_read` with the method fixed by
  our service: `rawRequest` for username/password, `rawHttpRequest` for API keys.
- API keys need Odoo 19 or later. Older versions use username/password over XML-RPC.
- Tested against real Odoo 18.0 and 19.0. No other connector has been run yet.
