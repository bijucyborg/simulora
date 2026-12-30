import { useEffect, useRef, useState } from "react";
import { address, get, send } from "./api";
import { Assumptions } from "./Assumptions";
import { Compare } from "./Compare";
import { LoadView } from "./LoadView";
import { useMe } from "./me";
import { Method } from "./Method";
import { ProcessView } from "./ProcessView";
import { Roster } from "./Roster";
import type { Figure, LoadResult, ProcessResult, Scenario, ShiftResult } from "./types";
import { figureText, madeAt } from "./units";

const MAIN = {
  shift_planning: ["Labour cost", "People working", "Hours planned", "Chance that every order is on time",
    "Chance that the kits in the plan are on time"],
  load_planning: ["Freight cost", "Pallets", "Containers", "Chance that every container is on time"],
  process_simulation: ["Throughput per day", "Average wait in queues", "Peak station utilization", "Bottleneck stage"],
};
type View = "plan" | "assumptions" | "method" | "compare";

function answer(scenario: Scenario, figures: Figure[]): { text: string; good: boolean } {
  const n = (label: string) => Number(figures.find((f) => f.label === label)?.value ?? 0);
  if (scenario.pack === "load_planning") {
    const left = n("Pallets not shipped");
    return { good: !left, text: left ? `${left} ${left === 1 ? "pallet" : "pallets"} cannot be shipped in time.` : "Everything can be shipped in time." };
  }
  if (scenario.pack === "process_simulation") {
    const peak = n("Peak station utilization");
    const neck = String(figures.find((f) => f.label === "Bottleneck stage")?.value ?? "");
    const maxTarget = scenario.data.target_utilization_max / 100;
    return peak > maxTarget
      ? { good: false, text: `${neck || "A stage"} is overloaded at ${Math.round(peak * 100)}% utilization.` }
      : { good: true, text: `The process runs smoothly — peak load is ${Math.round(peak * 100)}% at ${neck || "the busiest stage"}.` };
  }
  if (figures[0].value === "No plan is possible") return { good: false, text: "No plan is possible with these rules." };
  const late = n("Kits not finished in time");
  return { good: !late, text: late ? `${late} ${late === 1 ? "kit" : "kits"} will not be finished in time.` : "Every order can be finished in time." };
}

/** "Everything ships in time (a good plan, not proven to be the cheapest)" repeats the headline: keep the remark. */
function proof(text: string): string {
  const remark = /\((.+)\)$/.exec(text)?.[1] ?? text;
  return `${remark[0].toUpperCase()}${remark.slice(1)}.`;
}

export function PlanView({ scenarios, busy, reload }: { scenarios: Scenario[]; busy: boolean; reload: () => Promise<void> }) {
  const mayPlan = useMe().can("plan");
  const [chosen, setChosen] = useState(scenarios.at(-1)!.id);
  const [view, setView] = useState<View>("plan");
  const [results, setResults] = useState<Record<string, ShiftResult | LoadResult | ProcessResult>>({});
  const [problem, setProblem] = useState("");
  const [reading, setReading] = useState(false);
  const count = useRef(scenarios.length);
  useEffect(() => { // Show a new version as soon as it exists.
    if (scenarios.length > count.current) {
      setChosen(scenarios.at(-1)!.id);
      setView("plan");
    }
    count.current = scenarios.length;
  }, [scenarios]);

  const s = scenarios.find((x) => x.id === chosen) ?? scenarios.at(-1)!;
  const run = s.run;
  const result = run ? results[run.id] : undefined;
  const ready = run?.status === "succeeded" ? run.id : null;
  const have = !!result;
  useEffect(() => {
    if (!ready || have) return;
    get<{ result: ShiftResult }>(`~/runs/${ready}`)
      .then((r) => setResults((all) => ({ ...all, [ready]: r.result })))
      .catch((e: Error) => setProblem(e.message));
  }, [ready, have]);

  const plan = () => send(`~/scenarios/${s.id}/runs`).then(reload).catch((e: Error) => setProblem(e.message));
  const says = result && answer(s, result.figures);
  const advice = result?.figures.filter((f) => f.label === "What would help" || f.label === "Missing parts") ?? [];
  return (
    <section className="work" aria-label="Plan">
      <header>
        {scenarios.length > 1 && (
          <div className="versions" role="group" aria-label="Versions">
            {scenarios.map((x) => <button key={x.id} aria-pressed={x.id === s.id} onClick={() => setChosen(x.id)}>{x.name}</button>)}
          </div>
        )}
        <div className="title">
          <h1>{s.name}</h1>
          {ready && <a className="button" href={address(`~/runs/${ready}/export.xlsx`)} download>Download Excel</a>}
        </div>
        <div className="tabs" role="group" aria-label="View">
          <button aria-pressed={view === "plan"} onClick={() => setView("plan")}>Plan</button>
          <button aria-pressed={view === "assumptions"} onClick={() => setView("assumptions")}>What it assumes</button>
          <button aria-pressed={view === "method"} onClick={() => setView("method")}>How it was worked out</button>
          {scenarios.length > 1 && <button aria-pressed={view === "compare"} onClick={() => setView("compare")}>Compare</button>}
        </div>
      </header>
      {s.origin && (
        <details className="origin">
          <summary>From {s.origin.systems.join(" and ")}, read {madeAt(s.origin.read_at)}</summary>
          <ul>{s.origin.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          {!!s.origin.steps?.length && <details className="how"><summary>Under the hood</summary><ul className="steps">{s.origin.steps.map((x) => <li key={x}>{x}</li>)}</ul></details>}
          {mayPlan && <button disabled={reading} onClick={async () => {
            setReading(true);
            await send(`~/scenarios/${s.id}/refresh`).then(reload).catch((e: Error) => setProblem(e.message));
            setReading(false);
          }}>{reading ? "Reading your systems" : "Read again and make a new version"}</button>}
        </details>
      )}
      {s.people_from && <p className="origin">People from {s.people_from.system}, read {madeAt(s.people_from.read_at)}</p>}
      {problem && <p className="alert" role="alert">{problem} <button onClick={() => setProblem("")}>Dismiss</button></p>}

      {view === "plan" && (
        <div className="body">
          {!run && busy && <div role="status"><p>The assistant is working on this version.</p><div className="skeleton tall" /></div>}
          {!run && !busy && <div className="empty"><p>This version has not been planned yet.</p>{mayPlan && <button className="primary" onClick={plan}>Make the plan</button>}</div>}
          {run?.status === "failed" && <div className="empty"><p>{run.error}</p>{mayPlan && <button onClick={plan}>Try again</button>}</div>}
          {run && (run.status === "queued" || run.status === "running" || (ready && !result)) && (
            <div role="status">
              <p><strong>{run.status === "queued" ? "Waiting to start" : "Making the plan"}</strong>. This usually takes one to four minutes.</p>
              <div className="skeleton tall" />
            </div>
          )}
          {result && says && (
            <>
              <p className="answer" data-good={says.good}>{says.text}</p>
              <p className="quiet">{proof(figureText(result.figures[0]))}</p>
              <dl className="figures">
                {MAIN[s.pack].map((label) => result.figures.find((f) => f.label === label)).filter((f) => !!f).map((f) => (
                  <div key={f.label}><dt>{f.label}</dt><dd>{figureText(f)}</dd></div>
                ))}
              </dl>
              {result.reliability && <p className="quiet">{s.caution}</p>}
              {advice.length > 0 && <div className="note"><strong>What would help</strong><ul>{advice.map((a, i) => <li key={i}>{a.label === "Missing parts" && <strong>Missing: </strong>}{figureText(a)}</li>)}</ul></div>}
              {s.pack === "shift_planning"
                ? <Roster data={s.data} result={result as ShiftResult} />
                : s.pack === "process_simulation"
                ? <ProcessView data={s.data} result={result as ProcessResult} />
                : <LoadView key={run!.id} data={s.data} result={result as LoadResult} />}
            </>
          )}
        </div>
      )}
      <div className="body" hidden={view !== "assumptions"}>
        <Assumptions key={`${s.id}${run?.id ?? ""}`} scenario={s} onPlanned={async (id) => {
          await reload();
          setChosen(id);
          setView("plan");
        }} />
      </div>
      {view === "method" && <div className="body">{result && run
        ? <Method key={run.id} run={run.id} method={result.method} />
        : <p>There is no finished plan for this version yet.</p>}</div>}
      {view === "compare" && <div className="body"><Compare key={s.id} scenarios={scenarios} selected={s} /></div>}
    </section>
  );
}
