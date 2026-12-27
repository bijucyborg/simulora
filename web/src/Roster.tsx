import { useState } from "react";
import { Bars } from "./Bars";
import { colourOf } from "./colours";
import type { ShiftData, ShiftResult } from "./types";
import { clock, dayName } from "./units";

export function Roster({ data, result }: { data: ShiftData; result: ShiftResult }) {
  const [by, setBy] = useState<"person" | "station">("person");
  const days = Array.from({ length: data.days }, (_, d) => d);
  const stationIds = data.stations.map((s) => s.id);
  const shift = new Map(data.shifts.map((s) => [s.id, s]));
  const kit = new Map(data.kits.map((k) => [k.id, k.name]));
  const { assignments } = result.plan;
  const hours = (worker: string) => assignments.filter((a) => a.worker_id === worker)
    .reduce((sum, a) => sum + shift.get(a.shift_id)!.duration_minutes - shift.get(a.shift_id)!.break_minutes, 0) / 60;
  const partly = (id: string) => {
    const o = result.plan.orders.find((x) => x.order_id === id);
    return o && o.completed < o.ordered ? ` (only ${o.completed} of ${o.ordered})` : "";
  };
  const swatch = (id: string) => <i className="swatch" style={{ background: colourOf(stationIds, id) }} />;
  return (
    <>
      <div className="bar">
        <h2>Who works when</h2>
        <div className="tabs small" role="group" aria-label="Arrange by">
          <button aria-pressed={by === "person"} onClick={() => setBy("person")}>By person</button>
          <button aria-pressed={by === "station"} onClick={() => setBy("station")}>By station</button>
        </div>
      </div>
      <p className="quiet">{data.shifts.map((s) => `${s.name}: ${clock(s.start_minute)} to ${clock(s.start_minute + s.duration_minutes)}`).join(". ")}.</p>
      <div className="scroll" tabIndex={0} role="region" aria-label="Roster">
        <table className="roster">
          <thead><tr><th scope="col">{by === "person" ? "Person" : "Station"}</th>
            {days.map((d) => <th scope="col" key={d}>{dayName(data.start_date, d)}</th>)}
            {by === "person" && <th scope="col" className="number">Hours</th>}</tr></thead>
          <tbody>
            {by === "person" ? data.workers.map((w) => (
              <tr key={w.id}><th scope="row">{w.name}</th>
                {days.map((d) => {
                  const a = assignments.find((x) => x.worker_id === w.id && x.day === d);
                  return <td key={d}>{a && <span className="slot" style={{ "--c": colourOf(stationIds, a.station_id) } as React.CSSProperties}>
                    <b>{data.stations.find((s) => s.id === a.station_id)!.name}</b>{shift.get(a.shift_id)!.name}</span>}</td>;
                })}
                <td className="number">{hours(w.id)}</td></tr>
            )) : data.stations.map((s) => (
              <tr key={s.id}><th scope="row">{swatch(s.id)}{s.name}<small>{s.seats} places</small></th>
                {days.map((d) => <td key={d}>{data.shifts.map((sh) => {
                  const here = assignments.filter((a) => a.station_id === s.id && a.day === d && a.shift_id === sh.id);
                  return here.length > 0 && <p key={sh.id}><b>{sh.name}, {here.length}</b>
                    {here.map((a) => data.workers.find((w) => w.id === a.worker_id)!.name).join(", ")}</p>;
                })}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.reliability && (
        <div className="pair">
          <Bars title="Chance that each order is on time" rows={Object.entries(result.reliability.order_on_time)
            .map(([id, share]) => ({ share, label: `${id}, ${kit.get(data.orders.find((o) => o.id === id)?.kit_id ?? "") ?? ""}${partly(id)}` }))} />
          <Bars title="How busy each station is" rows={result.reliability.stations
            .map((s) => ({ share: s.busy_share, label: data.stations.find((x) => x.id === s.station_id)?.name ?? s.station_id }))} />
        </div>
      )}
    </>
  );
}
