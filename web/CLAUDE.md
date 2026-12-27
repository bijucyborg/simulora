# Interface (`web/`)

- `PRODUCT.md` says who it is for.
- Develop: `npm run dev` (port 5173, uses the running stack). Check: `npm test`, `npm run build`, and `npm run e2e`
  against the running stack. The browser tests need Chrome, and leave demo conversations behind in its database.
- Editable fields come from each pack's `assumptions.py`; `units.ts` converts units. A test checks every path.
- Figures must read the same in chat and on screen: `units.ts` rounds a half to the even number, as Python does.
- An effect must not return the result of `scrollIntoView`: newer Chrome returns a promise there and React crashes.
- Colours in `colours.ts` are in a validated order for colour-blind readers. Do not reorder or add to them.
