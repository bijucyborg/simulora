import { useState } from "react";
import { useLink, useMe } from "./me";
import type { PackName, PlanWish, System } from "./types";

const RECIPES: { pack: PackName; role: System["role"]; title: string; days: number; button: string; about: string }[] = [
  { pack: "shift_planning", role: "workforce", title: "Shifts", days: 5, button: "Plan the shifts",
    about: "Open orders, kit contents and stock from the ERP. People, skills and absences from the workforce planner." },
  { pack: "load_planning", role: "transport", title: "Shipments", days: 14, button: "Plan the shipments",
    about: "Open orders and carton sizes from the ERP. Departures, free space and prices from the TMS." },
];

function nextMonday(): string {
  const d = new Date();
  d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7));
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function Row({ recipe, erps, others, onPlan }: {
  recipe: (typeof RECIPES)[number]; erps: System[]; others: System[]; onPlan: (wish: PlanWish) => Promise<void>;
}) {
  const [erp, setErp] = useState(erps[0].id);
  const [other, setOther] = useState(others[0].id);
  const [start, setStart] = useState(nextMonday);
  const [days, setDays] = useState(String(recipe.days));
  const [busy, setBusy] = useState(false);
  const pick = (label: string, list: System[], value: string, set: (id: string) => void) => list.length > 1 &&
    <label>{label}<select value={value} onChange={(e) => set(e.target.value)}>{list.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>;
  return (
    <li>
      <form onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        await onPlan({ pack: recipe.pack, erp_id: erp, other_id: other, start, days: Number(days) });
        setBusy(false);
      }}>
        <h3>{recipe.title}</h3>
        <p>{recipe.about}</p>
        <div className="wish">
          {pick("ERP", erps, erp, setErp)}
          {pick(recipe.role === "workforce" ? "Workforce planner" : "TMS", others, other, setOther)}
          <label>First day<input type="date" required value={start} onChange={(e) => setStart(e.target.value)} /></label>
          <label>Days<input type="number" required min={1} max={28} value={days} onChange={(e) => setDays(e.target.value)} /></label>
          <button className="primary" disabled={busy}>{busy ? "Reading your systems" : recipe.button}</button>
        </div>
      </form>
    </li>
  );
}

export function FromSystems({ systems, onPlan }: { systems: System[]; onPlan: (wish: PlanWish) => Promise<void> }) {
  const { can } = useMe();
  const link = useLink();
  const [copied, setCopied] = useState(false);
  const erps = systems.filter((s) => s.role === "erp");
  const possible = RECIPES.map((r) => ({ r, others: systems.filter((s) => s.role === r.role) }))
    .filter((x) => erps.length && x.others.length);
  const others = systems.filter((s) => s.role === "any" || s.explorable);
  if (!possible.length && others.length) return (
    <>
      <h2>Plan with your own data</h2>
      <p>The assistant can look in {others.map((s) => s.name).join(", ")}. Say above what you need, and it finds the data itself.</p>
    </>
  );
  return (
    <>
      <h2>Plan with your own data</h2>
      {possible.length === 0 && (can("connect")
        ? <p>Connect your business systems on the <a href={link("/systems")}>Your systems</a> page.</p>
        : <div className="note once"><p>No business system is connected yet. Ask an Integrator or Admin of this workspace, and send them this link:</p>
          <button onClick={() => navigator.clipboard.writeText(`${location.origin}/${link("/systems")}`).then(() => setCopied(true)).catch(() => undefined)}>
            {copied ? "Copied" : "Copy link"}</button></div>)}
      {possible.length > 0 && <ul className="examples own">{possible.map(({ r, others }) =>
        <Row key={r.pack} recipe={r} erps={erps} others={others} onPlan={onPlan} />)}</ul>}
    </>
  );
}
