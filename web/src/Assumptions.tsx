import { useId, useState } from "react";
import { send } from "./api";
import { useMe } from "./me";
import type { Change, Entry, Scenario } from "./types";
import { dayName, fromInput, toInput, UNIT } from "./units";

type Edits = Record<string, { value: unknown; text?: string; problem?: string }>;

function Field({ entry, row, edit, start, days, currency, onEdit }: {
  entry: Entry; row: string; edit?: Edits[string]; start: string; days: number; currency: string;
  onEdit: (edit: Edits[string]) => void;
}) {
  const id = useId();
  const value = edit ? edit.value : entry.value;
  const mark = entry.assumed && !edit && <em className="guess">Filled in by the assistant</em>;
  if (entry.kind === "text") return <span className="field wide">{entry.label && <span>{entry.label}</span>}<span className="fixed">{String(entry.value)}</span>{mark}</span>;
  const label = <><span className="hidden">{row}: </span>{entry.label}{mark && <span className="hidden">, </span>}{mark}</>;
  if (entry.kind === "days") {
    const away = value as number[];
    return (
      <fieldset className="field" data-changed={!!edit}><legend>{label}</legend>
        <span className="days">{Array.from({ length: days }, (_, d) => (
          <button key={d} type="button" aria-pressed={away.includes(d)} onClick={() =>
            onEdit({ value: away.includes(d) ? away.filter((x) => x !== d) : [...away, d].sort((a, b) => a - b) })}>{dayName(start, d)}</button>
        ))}</span></fieldset>
    );
  }
  if (entry.kind === "toggle") return (
    <span className="field" data-changed={!!edit}><label className="check"><input type="checkbox" checked={!!value} onChange={(e) => onEdit({ value: e.target.checked })} />{label}</label></span>
  );
  if (entry.kind === "day") return (
    <span className="field" data-changed={!!edit}><label htmlFor={id}>{label}</label>
      <select id={id} value={String(value)} onChange={(e) => onEdit({ value: Number(e.target.value) })}>
        {Array.from({ length: Math.max(days, Number(entry.value) + 1) }, (_, d) => <option key={d} value={d}>{dayName(start, d, true)}</option>)}</select></span>
  );
  return (
    <span className="field" data-changed={!!edit}><label htmlFor={id}>{label}</label>
      <span className="unit">
        <input id={id} type={entry.kind === "moment" ? "datetime-local" : "number"} step="any" aria-invalid={!!edit?.problem}
          aria-describedby={edit?.problem ? `${id}p` : undefined} value={edit?.text ?? toInput(entry, start)}
          onChange={(e) => {
            const read = fromInput(entry, e.target.value, start);
            onEdit("problem" in read ? { value: null, text: e.target.value, problem: read.problem } : { value: read.value, text: e.target.value });
          }} />
        {entry.kind === "money" ? currency : UNIT[entry.kind]}</span>
      {edit?.problem && <span className="problem" id={`${id}p`}>{edit.problem}</span>}</span>
  );
}

export function Assumptions({ scenario, onPlanned }: { scenario: Scenario; onPlanned: (id: string) => Promise<void> }) {
  const mayPlan = useMe().can("plan");
  const [edits, setEdits] = useState<Edits>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const paths = Object.keys(edits);
  const invalid = paths.some((p) => edits[p].problem);
  const start_date = scenario.data.start_date;
  const currency = "currency" in scenario.data ? scenario.data.currency : "";
  const days = scenario.pack === "shift_planning" ? scenario.data.days : 0;

  const edit = (entry: Entry) => (next: Edits[string]) => setEdits(({ [entry.path]: _, ...rest }) =>
    !next.problem && JSON.stringify(next.value) === JSON.stringify(entry.value) ? rest : { ...rest, [entry.path]: next });

  async function plan() {
    setBusy(true);
    setProblem("");
    try {
      const changes: Change[] = paths.map((path) => ({ op: "set", path, value: JSON.stringify(edits[path].value) }));
      const made = await send<{ scenario_id: string }>(`~/scenarios/${scenario.id}/changes`, { changes });
      setEdits({});
      await onPlanned(made.scenario_id);
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="assume" onSubmit={(e) => { e.preventDefault(); if (paths.length && !invalid && !busy) plan(); }}>
      <p>The plan is built on the values below. {mayPlan && "Change what is not right, then plan again. "}{mayPlan && scenario.run && "The current plan stays, so you can compare."}</p>
      <fieldset disabled={!mayPlan}>{scenario.assumptions.map((section, i) => {
        const guesses = section.rows.flatMap((r) => r.entries).filter((e) => e.assumed).length;
        return (
        <details key={section.title} open={i < 2 || guesses > 0}>
          <summary>{section.title}<small>{section.rows.length}</small>{guesses > 0 && <small className="guess">{guesses} to check</small>}</summary>
          {section.help && <p className="quiet">{section.help}</p>}
          {section.rows.map((row) => (
            <div className="row" key={row.label}><h3>{row.label}</h3>
              <div>{row.entries.map((e, n) => <Field key={e.path || n} entry={e} row={row.label} edit={edits[e.path]} start={start_date}
                days={days} currency={currency} onEdit={edit(e)} />)}</div></div>
          ))}
        </details>);
      })}</fieldset>
      {(paths.length > 0 || problem) && (
        <div className="save" role="region" aria-label="Changes">
          {problem && <p className="alert" role="alert">{problem}</p>}
          <span>{paths.length === 1 ? "1 change" : `${paths.length} changes`}{invalid && ". Correct the marked values first."}</span>
          <button type="button" disabled={busy} onClick={() => { setEdits({}); setProblem(""); }}>Undo all</button>
          <button className="primary" disabled={busy || invalid || !paths.length}>{busy ? "Starting" : "Plan with these changes"}</button>
        </div>
      )}
    </form>
  );
}
