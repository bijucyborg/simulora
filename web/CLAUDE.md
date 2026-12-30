# Interface (`web/`)

- `PRODUCT.md` says who it is for.
- Develop: `npm run dev` (port 5173, uses the running stack). Check: `npm test`, `npm run build`, and `npm run e2e`
  against a stack of its own: they create the first account and leave conversations behind. Use another
  `COMPOSE_PROJECT_NAME`, `SIMULORA_PORT` and `SIMULORA_VERSION`, and set `BASE_URL` and `DEMO_ERP_PORT` (a test changes stock there). They need Chrome.
- `Gate.tsx` handles everything before a workspace is open. `~/` in an address means the current workspace (`api.ts`).
- Hide what a role may not do with `useMe().can(...)`; the server checks it again.
- Editable fields come from each pack's `assumptions.py`; `units.ts` converts units. A test checks every path.
- Figures must read the same in chat and on screen: `units.ts` rounds a half to the even number, as Python does.
- An effect must not return the result of `scrollIntoView`: newer Chrome returns a promise there and React crashes.
- Colours in `colours.ts` are in a validated order for colour-blind readers. Do not reorder or add to them.
