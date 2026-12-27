/** Validated order for colour-blind readers. Always shown next to a name, never as the only sign. */
const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];

/** Colour belongs to the thing, by its place in the scenario. After eight, everything else is grey. */
export const colourOf = (ids: string[], id: string) => SERIES[ids.indexOf(id)] ?? "#8a8a8a";
