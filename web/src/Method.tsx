import { useState } from "react";
import { send } from "./api";
import type { Method as Made } from "./types";

const RESULTS = {
  best: "Found the best possible answer",
  close: "Found an answer very close to the best possible",
  good: "Found a good answer before the time ran out",
  none: "Found no answer within the rules",
};
const VERDICT = { passed: "passed", failed: "not passed", unsure: "not certain" };
const percent = (x: number) => `${Math.round(x * 100)}%`;
const n = (x: number) => x.toLocaleString("en");
const seconds = (x: number) => (x < 1 ? "less than a second" : x < 1.5 ? "1 second" : `${Math.round(x)} seconds`);

interface Again { rules: { rule: string; cases: number }[]; broken: number; runs: number; same: boolean }

/** Shows what really ran for this plan. The planners write this record while they work. */
export function Method({ run, method }: { run: string; method?: Made }) {
  const [again, setAgain] = useState<Again | null>(null);
  const [state, setState] = useState<"" | "busy" | "failed">("");
  const check = async () => {
    setState("busy");
    setAgain(null);
    try { setAgain(await send<Again>(`~/runs/${run}/check`)); setState(""); } catch { setState("failed"); }
  };
  const good = again && !again.broken && again.same;
  return (
    <div className="method">
      <p className="lead">No AI made this plan. Two open-source programs calculated it from the assumptions you can see and change.
        The assistant only fills in assumptions, starts the programs and explains what they found.</p>
      {method ? <>
        <ol className="made">
          <li>
            <h2>OR-Tools searched for the plan</h2>
            <p>It weighs up every choice at the same time and keeps to every limit. It did this in {method.solves.length} rounds:</p>
            <div className="scroll" tabIndex={0} role="region" aria-label="Rounds"><table>
              <thead><tr><th scope="col">Goal</th><th scope="col" className="number">Choices</th><th scope="col" className="number">Limits</th><th scope="col">Result</th></tr></thead>
              <tbody>{method.solves.map((s) => (
                <tr key={s.goal}><th scope="row">{s.goal}</th><td className="number">{n(s.choices)}</td><td className="number">{n(s.limits)}</td>
                  <td>{RESULTS[s.result]}, in {seconds(s.seconds)}
                    {s.result === "good" && s.gap !== null && <small>At most {Math.ceil(s.gap * 100)}% better is possible</small>}</td></tr>
              ))}</tbody></table></div>
          </li>
          {method.choice && <li>
            <h2>The simulation chose the plan</h2>
            <p>{method.choice.tried === 1
              ? `The cheapest plan already held up in ${percent(method.choice.chosen)} of ${n(method.choice.runs)} simulated runs, so nothing was added.`
              : `The cheapest plan held up in only ${percent(method.choice.first)} of the simulated runs. OR-Tools then added people where things went wrong, and SimPy played ${n(method.choice.tried)} plans through. The chosen one held up in ${percent(method.choice.chosen)}.`}</p>
            <p className="quiet">The aim was {percent(method.choice.aim)}. The chance shown with the plan comes from new runs that had no part in this choice.</p>
          </li>}
          <li>
            <h2>A separate check looked for mistakes</h2>
            <p>It shares no code with the search. A plan that breaks a rule is never shown.</p>
            <ul className="rules">{method.rules.map((r) => <li key={r.rule}>{r.rule}<small>{n(r.cases)} checked</small></li>)}</ul>
          </li>
          {method.simulation && <li>
            <h2>SimPy played it through {n(method.simulation.runs)} times</h2>
            <p>Each time with different luck. This is where the chances of being on time come from.</p>
            <ul className="rules">{method.simulation.varied.map((v) => <li key={v}>{v}</li>)}</ul>
          </li>}
          {!!method.tests?.length && <li>
            <h2>The result was tested</h2>
            <ul className="rules">{method.tests.map((t) => <li key={t.name}>{t.name}: {VERDICT[t.result]}<small>{t.text}</small></li>)}</ul>
          </li>}
        </ol>
      </> : <p className="note">This plan was made before or-simul kept a record of each step. Plan it again to get one. You can still check it now.</p>}

      <h2>Check it yourself</h2>
      <p>This runs the separate check and the simulation again on the saved plan. An untouched plan gives exactly the same result.</p>
      <button onClick={check} disabled={state === "busy"}>{state === "busy" ? "Checking" : "Check it again now"}</button>
      <div role="status">
        {again && (good
          ? <p className="good">No broken rules in {n(again.rules.reduce((sum, r) => sum + r.cases, 0))} checks
            {again.runs > 0 && `, and ${n(again.runs)} simulated runs gave exactly the same result`}.</p>
          : <p className="alert">{again.broken ? `${n(again.broken)} rules are broken. ` : ""}{again.same ? "" : "The simulation gave a different result. "}
            Do not use this plan. Make it again.</p>)}
        {state === "failed" && <p className="alert">The check could not run. Please try again.</p>}
      </div>

      {method && <>
        <h2>The programs</h2>
        <ul className="tools">{method.tools.map((t) => (
          <li key={t.name}><a href={t.url} target="_blank" rel="noreferrer">{t.name}</a> {t.version} {t.role}.
            <small>By {t.maker}. Free to use, under the {t.licence} licence.</small></li>
        ))}</ul>
        {!method.ai_key_here && <p className="quiet">They ran in a separate part of or-simul that has no key for any AI model.</p>}
      </>}
    </div>
  );
}
