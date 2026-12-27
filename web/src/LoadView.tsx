import { Component, lazy, type ReactNode, Suspense, useState } from "react";
import { colourOf } from "./colours";
import type { LoadData, LoadResult, Pallet } from "./types";
import { moment, percent } from "./units";

const Scene = lazy(() => import("./Scene"));
const MODE = { truck: "Road", rail: "Rail", vessel: "Sea" };

class Fallback extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <p className="note">This browser cannot show the 3D view. The loading list has the same information.</p> : this.props.children;
  }
}

/** The carton most of a pallet consists of gives it its colour. */
function mainCarton(p: Pallet) {
  const n = new Map<string, number>();
  for (const b of p.boxes) n.set(b.carton_id, (n.get(b.carton_id) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1]);
}

export function LoadView({ data, result }: { data: LoadData; result: LoadResult }) {
  const { containers, pallets, unshipped } = result.plan;
  const [containerId, setContainer] = useState(containers[0]?.id);
  const [palletId, setPallet] = useState<string | null>(null);
  const [step, setStep] = useState<number | null>(null);
  const byId = new Map(pallets.map((p) => [p.id, p]));
  const cartonIds = data.cartons.map((c) => c.id);
  const name = (id: string) => data.cartons.find((c) => c.id === id)?.name ?? id;
  const container = containers.find((c) => c.id === containerId);
  const type = data.containers.find((t) => t.id === container?.type_id);
  const pallet = palletId ? byId.get(palletId) : undefined;
  const layers = pallet ? [...new Set(pallet.boxes.map((b) => b.z))].sort((a, b) => a - b) : [];
  const total = pallet ? layers.length : container?.placements.length ?? 0;
  const shown = Math.min(step ?? total, total);
  const open = (p: string | null) => { setPallet(p); setStep(null); };

  const boxes = pallet
    ? pallet.boxes.filter((b) => layers.indexOf(b.z) < shown).map((b, i) => ({
      key: `${i}`, x: b.x, y: b.y, z: b.z + data.pallet.deck_height_mm, l: b.length_mm, w: b.width_mm, h: b.height_mm,
      colour: colourOf(cartonIds, b.carton_id) }))
    : container?.placements.slice(0, shown).map((q) => {
      const p = byId.get(q.pallet_id)!;
      return { key: p.id, x: q.x, y: q.y, z: q.z, l: q.length_mm, w: q.width_mm, h: p.height_mm,
        colour: colourOf(cartonIds, mainCarton(p)[0][0]) };
    }) ?? [];
  const room = pallet
    ? { l: data.pallet.length_mm, w: data.pallet.width_mm, h: pallet.height_mm }
    : { l: type?.length_mm ?? 1, w: type?.width_mm ?? 1, h: type?.height_mm ?? 1 };
  const used = new Set((pallet ? [pallet] : container?.placements.map((q) => byId.get(q.pallet_id)!) ?? [])
    .flatMap((p) => (pallet ? p.boxes.map((b) => b.carton_id) : [mainCarton(p)[0][0]])));

  return (
    <>
      {unshipped.length > 0 && (
        <div className="alert"><strong>Not shipped</strong>
          <ul>{[...Map.groupBy(unshipped, (u) => u.reason)].map(([reason, list]) => <li key={reason}>{list.length} pallets: {reason}</li>)}</ul></div>
      )}
      {containers.length > 0 && <h2>Departures</h2>}
      <div className="scroll" tabIndex={0} role="region" aria-label="Departures">
        {containers.length > 0 && <table className="board">
          <thead><tr><th scope="col">Leaves</th><th scope="col">Departure</th><th scope="col">Arrives</th><th scope="col">Container</th>
            <th scope="col" className="number">Pallets</th><th scope="col" className="number">On time</th></tr></thead>
          <tbody>
            {[...containers].map((c) => ({ c, x: data.services.find((s) => s.id === c.service_id)! }))
              .sort((a, b) => a.x.departs_minute - b.x.departs_minute).map(({ c, x }) => (
                <tr key={c.id} data-on={c.id === containerId}>
                  <td>{moment(data.start_date, x.departs_minute)}</td><td>{x.name}<small>{MODE[x.mode]}</small></td>
                  <td>{moment(data.start_date, x.arrives_minute)}</td>
                  <td><button aria-pressed={c.id === containerId} onClick={() => { setContainer(c.id); open(null); }}>
                    {c.id}, {data.containers.find((t) => t.id === c.type_id)?.name}</button></td>
                  <td className="number">{c.placements.length}</td>
                  <td className="number">{result.reliability ? percent(result.reliability.container_on_time[c.id]) : ""}</td>
                </tr>
              ))}
          </tbody>
        </table>}
      </div>
      {container && type && (
        <>
          <div className="bar">
            <h2>{pallet ? `Pallet ${pallet.id}` : `How to load ${container.id}`}</h2>
            {pallet && <button onClick={() => open(null)}>Back to {container.id}</button>}
          </div>
          <div className="load">
            <div>
              <div className="scene">
                <Fallback><Suspense fallback={<div className="skeleton tall" />}>
                  <Scene key={pallet?.id ?? container.id} boxes={boxes} room={room} deck={pallet ? data.pallet.deck_height_mm : 0}
                    onPick={pallet ? undefined : open} />
                </Suspense></Fallback>
              </div>
              <label className="slider">{pallet ? `Layer ${shown} of ${total}` : `Pallet ${shown} of ${total}`}
                <input type="range" min={1} max={total} value={shown} onChange={(e) => setStep(Number(e.target.value))} /></label>
              <ul className="legend">{cartonIds.filter((id) => used.has(id)).map((id) =>
                <li key={id}><i className="swatch" style={{ background: colourOf(cartonIds, id) }} />{name(id)}</li>)}</ul>
              <p className="quiet">{pallet ? "Drag to turn, scroll to zoom." : "Drag to turn, scroll to zoom. The doors are at the open end, on the right. Each pallet has the colour of its main carton."}</p>
            </div>
            {pallet ? (
              <div><h3>On this pallet</h3>
                <ul className="plain">{mainCarton(pallet).map(([id, n]) => <li key={id}>{n} × {name(id)}</li>)}</ul>
                <p>{pallet.height_mm / 10} cm high, {Math.round(pallet.weight_g / 1000)} kg with the pallet.</p></div>
            ) : (
              <div><h3>Loading order</h3>
                <ol className="order" tabIndex={0} aria-label="Loading order">
                  {container.placements.map((q, i) => {
                    const p = byId.get(q.pallet_id)!;
                    const below = q.z > 0 && container.placements.find((o) => o.x === q.x && o.y === q.y && o.z === 0);
                    return <li key={p.id} data-later={i >= shown}><button onClick={() => open(p.id)}>{p.id}</button>
                      <span>{mainCarton(p).map(([id, n]) => `${n} × ${name(id)}`).join(", ")}
                        <small>{below ? `On top of ${below.pallet_id}` : `On the floor, ${(q.x / 1000).toFixed(1)} m from the front`}, {Math.round(p.weight_g / 1000)} kg</small></span></li>;
                  })}
                </ol></div>
            )}
          </div>
        </>
      )}
    </>
  );
}
