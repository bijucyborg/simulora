import { useEffect, useMemo, useState } from "react";
import { Bars } from "./Bars";
import type { ProcessData, ProcessResult } from "./types";
import { percent } from "./units";

const NODE_W = 166;
const NODE_H = 74;
const COL_GAP = 54;
const ROW_GAP = 28;
const PAD_X = 28;
const PAD_Y = 26;

function fmtMinutes(min: number): string {
  if (min < 60) return `${Math.round(min)} min`;
  return `${(min / 60).toFixed(1)} h`;
}

/** Auto-layout stages into left-to-right columns (stacking parallel branches cleanly in the same column). */
function computeLayout(data: ProcessData) {
  const depth = new Map<string, number>();
  for (const st of data.stages) depth.set(st.id, 0);
  // Longest path from start along all routes
  for (let pass = 0; pass < data.stages.length; pass++) {
    for (const r of data.routes) {
      for (let i = 0; i < r.stages.length - 1; i++) {
        const a = r.stages[i];
        const b = r.stages[i + 1];
        const next = (depth.get(a) ?? 0) + 1;
        if (next > (depth.get(b) ?? 0)) depth.set(b, next);
      }
    }
  }

  const cols = new Map<number, string[]>();
  for (const st of data.stages) {
    const col = depth.get(st.id) ?? 0;
    const list = cols.get(col) ?? [];
    list.push(st.id);
    cols.set(col, list);
  }

  const maxRows = Math.max(1, ...Array.from(cols.values(), (c) => c.length));
  const numCols = Math.max(1, ...Array.from(cols.keys(), (k) => k + 1));
  const hasRework = data.stages.some((st) => st.rework_percent > 0 && st.rework_to_stage_id);
  const contentH = maxRows * NODE_H + (maxRows - 1) * ROW_GAP;
  const width = PAD_X * 2 + numCols * NODE_W + (numCols - 1) * COL_GAP;
  const height = PAD_Y * 2 + contentH + (hasRework ? 46 : 0);

  const pos = new Map<string, { x: number; y: number }>();
  for (const [col, ids] of cols.entries()) {
    const colH = ids.length * NODE_H + (ids.length - 1) * ROW_GAP;
    const top = PAD_Y + (contentH - colH) / 2;
    ids.forEach((id, row) => {
      pos.set(id, { x: PAD_X + col * (NODE_W + COL_GAP), y: top + row * (NODE_H + ROW_GAP) });
    });
  }

  const edges: { from: string; to: string }[] = [];
  const seen = new Set<string>();
  for (const r of data.routes) {
    for (let i = 0; i < r.stages.length - 1; i++) {
      const key = `${r.stages[i]}->${r.stages[i + 1]}`;
      if (!seen.has(key)) {
        seen.add(key);
        edges.push({ from: r.stages[i], to: r.stages[i + 1] });
      }
    }
  }

  return { pos, edges, width, height, contentH };
}

export function ProcessView({ data, result }: { data: ProcessData; result: ProcessResult }) {
  const rel = result.reliability;
  const timeline = rel?.timeline ?? [];
  const [step, setStep] = useState(() => Math.max(0, Math.floor(timeline.length / 2)));
  const [playing, setPlaying] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);

  useEffect(() => {
    if (!playing || timeline.length <= 1) return;
    const timer = setInterval(() => {
      setStep((s) => (s + 1 >= timeline.length ? 0 : s + 1));
    }, 650);
    return () => clearInterval(timer);
  }, [playing, timeline.length]);

  const layout = useMemo(() => computeLayout(data), [data]);
  const planned = useMemo(() => new Map(result.plan.stages.map((p) => [p.stage_id, p])), [result.plan.stages]);
  const simStage = useMemo(() => new Map((rel?.stages ?? []).map((s) => [s.stage_id, s])), [rel?.stages]);
  const names = useMemo(() => new Map(data.stages.map((st) => [st.id, st.name])), [data.stages]);
  const snap = timeline[Math.min(step, Math.max(0, timeline.length - 1))];
  const snapByStage = useMemo(() => new Map((snap?.stages ?? []).map((x) => [x.stage_id, x])), [snap]);

  const hiTarget = data.target_utilization_max / 100;
  const loTarget = data.target_utilization_min / 100;

  return (
    <>
      {timeline.length > 0 && snap && (
        <section className="flow-wrap" aria-label="Auto-generated process flow and time replay">
          <div className="bar">
            <h2>Process flow &amp; bottleneck replay</h2>
            <div className="actions">
              <button type="button" onClick={() => setPlaying((p) => !p)}>
                {playing ? "Pause" : "Play day"}
              </button>
              <span className="quiet" aria-live="polite">
                Time <strong>{snap.label}</strong> · Completed <strong>{snap.completed}</strong> · In queues{" "}
                <strong>{snap.in_queues}</strong>
                {snap.reworked > 0 && <> · Reworked <strong>{snap.reworked}</strong></>}
              </span>
            </div>
          </div>

          <label className="slider">
            <span>Replay {snap.label}</span>
            <input
              type="range"
              min={0}
              max={timeline.length - 1}
              value={Math.min(step, timeline.length - 1)}
              onChange={(e) => { setPlaying(false); setStep(Number(e.target.value)); }}
            />
          </label>

          <div className="flow-canvas" tabIndex={0} role="region" aria-label="Process workflow diagram. The table below has the same information.">
            <svg viewBox={`0 0 ${layout.width} ${layout.height}`} width={layout.width} height={layout.height}>
              <defs>
                <marker id="flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#555555" />
                </marker>
                <marker id="rework-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#b83227" />
                </marker>
              </defs>

              {layout.edges.map(({ from, to }) => {
                const a = layout.pos.get(from);
                const b = layout.pos.get(to);
                if (!a || !b) return null;
                const x1 = a.x + NODE_W;
                const y1 = a.y + NODE_H / 2;
                const x2 = b.x;
                const y2 = b.y + NODE_H / 2;
                const mid = (x1 + x2) / 2;
                return (
                  <path
                    key={`${from}-${to}`}
                    d={`M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2 - 2} ${y2}`}
                    fill="none"
                    stroke="#777777"
                    strokeWidth="1.8"
                    markerEnd="url(#flow-arrow)"
                  />
                );
              })}

              {data.stages.filter((st) => st.rework_percent > 0 && st.rework_to_stage_id).map((st, idx) => {
                const a = layout.pos.get(st.id);
                const b = layout.pos.get(st.rework_to_stage_id);
                if (!a || !b) return null;
                const x1 = a.x + NODE_W / 2;
                const y1 = a.y + NODE_H;
                const x2 = b.x + NODE_W / 2;
                const y2 = b.y + NODE_H;
                const loopY = PAD_Y + layout.contentH + 22 + idx * 14;
                return (
                  <g key={`rw-${st.id}`}>
                    <path
                      d={`M ${x1} ${y1} L ${x1} ${loopY} L ${x2} ${loopY} L ${x2} ${y2 + 3}`}
                      fill="none"
                      stroke="#b83227"
                      strokeWidth="1.6"
                      strokeDasharray="5 4"
                      markerEnd="url(#rework-arrow)"
                    />
                    <text x={(x1 + x2) / 2} y={loopY - 5} textAnchor="middle" fill="#8b221a" fontSize="11" fontWeight="700">
                      {st.rework_percent}% rework → {names.get(st.rework_to_stage_id)}
                    </text>
                  </g>
                );
              })}

              {data.stages.map((st) => {
                const p = layout.pos.get(st.id);
                if (!p) return null;
                const stSnap = snapByStage.get(st.id);
                const stPlan = planned.get(st.id);
                const stSim = simStage.get(st.id);
                const liveUtil = stSnap?.utilization ?? stSim?.busy_share ?? 0;
                const avgUtil = stSim?.busy_share ?? 0;
                const hot = avgUtil > hiTarget || liveUtil >= 0.99;
                const warm = !hot && avgUtil >= loTarget;
                const fill = hot ? "#fdf0ee" : warm ? "#fef9db" : "#ffffff";
                const stroke = picked === st.id ? "#1b1b1b" : hot ? "#b83227" : warm ? "#c99e00" : "#bdbdbd";
                const barFill = hot ? "#b83227" : warm ? "#d9a900" : "#257de0";
                const queue = stSnap?.queue ?? 0;
                const added = stPlan?.added_workstations ?? 0;
                const label = st.name.length > 20 ? `${st.name.slice(0, 19)}…` : st.name;

                return (
                  <g
                    key={st.id}
                    transform={`translate(${p.x}, ${p.y})`}
                    style={{ cursor: "pointer" }}
                    onClick={() => setPicked((cur) => (cur === st.id ? null : st.id))}
                  >
                    <rect width={NODE_W} height={NODE_H} rx="8" fill={fill} stroke={stroke} strokeWidth={picked === st.id ? 2.4 : 1.5} />
                    <text x="10" y="21" fontSize="12.5" fontWeight="700" fill="#1b1b1b">{label}</text>
                    <text x="10" y="38" fontSize="11" fill="#555555">
                      {stPlan?.base_workstations ?? st.workstations}
                      {added > 0 ? ` + ${added}` : ""} stn · busy {stSnap?.busy ?? 0}/{stSnap?.capacity ?? st.workstations}
                    </text>
                    <rect x="10" y="48" width={NODE_W - 20} height="8" rx="4" fill="#e8e8e8" />
                    <rect x="10" y="48" width={Math.max(2, (NODE_W - 20) * Math.min(1, liveUtil))} height="8" rx="4" fill={barFill} />
                    <text x="10" y="68" fontSize="10.5" fill="#555555">Avg load {percent(avgUtil)}</text>
                    <text x={NODE_W - 10} y="68" textAnchor="end" fontSize="10.5" fontWeight="700" fill={queue > 3 ? "#8b221a" : "#1b1b1b"}>
                      Q: {queue}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
          <p className="quiet">
            Drag the slider or press <strong>Play day</strong> to watch queues and workstation load evolve across a typical simulated day.
            Red highlights stages exceeding your {data.target_utilization_max}% load target; yellow is inside your {data.target_utilization_min}–{data.target_utilization_max}% target zone.
          </p>
        </section>
      )}

      {rel && (
        <>
          <h2>Monte Carlo spread ({rel.runs} simulated runs)</h2>
          <dl className="figures">
            <div><dt>Throughput (P10–P90)</dt><dd>{rel.throughput_p10.toFixed(1)} – {rel.throughput_p90.toFixed(1)} / day</dd></div>
            <div><dt>Cycle time (median / P95)</dt><dd>{fmtMinutes(rel.p50_cycle_minutes)} / {fmtMinutes(rel.p95_cycle_minutes)}</dd></div>
            <div><dt>Queue wait (median / P95)</dt><dd>{fmtMinutes(rel.p50_wait_minutes)} / {fmtMinutes(rel.p95_wait_minutes)}</dd></div>
            <div><dt>Within {fmtMinutes(data.target_wait_minutes)} wait target</dt><dd>{percent(rel.within_target_wait)}</dd></div>
          </dl>

          <h2>Stage performance &amp; bottlenecks</h2>
          <div className="scroll" tabIndex={0} role="region" aria-label="Stage performance">
            <table className="board">
              <thead>
                <tr>
                  <th scope="col">Stage</th>
                  <th scope="col" className="number">Workstations</th>
                  <th scope="col" className="number">Mean work</th>
                  <th scope="col" className="number">Simulated load</th>
                  <th scope="col" className="number">Avg queue</th>
                  <th scope="col" className="number">Peak queue</th>
                  <th scope="col" className="number">Avg wait</th>
                </tr>
              </thead>
              <tbody>
                {result.plan.stages.map((p) => {
                  const s = simStage.get(p.stage_id);
                  return (
                    <tr key={p.stage_id} data-on={picked === p.stage_id || p.stage_id === rel.bottleneck_stage_id}>
                      <th scope="row">
                        {names.get(p.stage_id) ?? p.stage_id}
                        {p.stage_id === rel.bottleneck_stage_id && <small>Bottleneck</small>}
                      </th>
                      <td className="number">
                        {p.total_workstations}
                        {p.added_workstations > 0 && <small>(+{p.added_workstations} added)</small>}
                      </td>
                      <td className="number">{fmtMinutes(p.effective_minutes_per_unit)}</td>
                      <td className="number">{s ? percent(s.busy_share) : ""}</td>
                      <td className="number">{s ? s.mean_queue.toFixed(1) : ""}</td>
                      <td className="number">{s ? s.max_queue : ""}</td>
                      <td className="number">{s ? fmtMinutes(s.mean_wait_minutes) : ""}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="pair">
            <Bars
              title="Simulated utilization by stage"
              rows={rel.stages.map((x) => ({ share: x.busy_share, label: names.get(x.stage_id) ?? x.stage_id }))}
            />
            {rel.frontier.length > 1 && (
              <section>
                <h3>Where extra workstations help most</h3>
                <div className="scroll" tabIndex={0} role="region" aria-label="Capacity investment curve">
                  <table className="board">
                    <thead>
                      <tr>
                        <th scope="col">Added</th>
                        <th scope="col">Best placement</th>
                        <th scope="col" className="number">Throughput</th>
                        <th scope="col" className="number">Avg wait</th>
                        <th scope="col" className="number">Peak load</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rel.frontier.map((f) => (
                        <tr key={f.extra_workstations}>
                          <td>+{f.extra_workstations}</td>
                          <td>
                            {Object.entries(f.allocation).length === 0
                              ? "Baseline"
                              : Object.entries(f.allocation).map(([k, n]) => `+${n} ${names.get(k) ?? k}`).join(", ")}
                          </td>
                          <td className="number">{f.throughput_per_day.toFixed(1)}/d</td>
                          <td className="number">{fmtMinutes(f.mean_wait_minutes)}</td>
                          <td className="number">{percent(f.peak_utilization)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </div>
        </>
      )}
    </>
  );
}
