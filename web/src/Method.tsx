import { useEffect, useRef, useState } from "react";
import { get, send } from "./api";
import { useMe } from "./me";
import { RawRun } from "./Raw";
import type { Method as Made } from "./types";

const RESULTS = {
  best: "Found the best possible answer",
  close: "Found an answer very close to the best possible",
  good: "Found a good answer, not proven to be the best",
  none: "Found no answer within the rules",
};
const VERDICT = { passed: "passed", failed: "not passed", unsure: "not certain" };
const percent = (x: number) => `${Math.round(x * 100)}%`;
const n = (x: number) => x.toLocaleString("en");
const seconds = (x: number) => (x < 1 ? "less than a second" : x < 1.5 ? "1 second" : `${Math.round(x)} seconds`);

interface Again { rules: { rule: string; cases: number }[]; broken: number; runs: number; same: boolean }

/** Makes the plan again from its input alone and compares fingerprints. */
function Repeat({ run, method }: { run: string; method: Made }) {
  const [state, setState] = useState<"" | "busy" | "failed">("");
  const [again, setAgain] = useState<Made | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const mine = method.fingerprints!;
  const repeat = async () => {
    setState("busy");
    setAgain(null);
    try {
      const { run_id } = await send<{ run_id: string }>(`~/runs/${run}/repeat`);
      while (alive.current) {
        const r = await get<{ status: string; result: { method: Made } | null }>(`~/runs/${run_id}`);
        if (r.status === "failed") throw new Error();
        if (r.result) { setAgain(r.result.method); setState(""); return; }
        await new Promise((done) => setTimeout(done, 2000));
      }
    } catch { setState("failed"); }
  };
  const theirs = again?.fingerprints;
  return (
    <>
      <button onClick={repeat} disabled={state === "busy"}>{state === "busy" ? "Making it again, this can take some minutes" : "Make this plan again and compare"}</button>
      <div role="status">
        {theirs && (theirs.result === mine.result
          ? <p className="good">Identical. The new plan has the same fingerprint, <code>{theirs.result.slice(0, 16)}</code>.</p>
          : <p className="alert">{theirs.code !== mine.code ? "The new plan is different, because Simulora was updated after this one was made."
            : !again.repeatable || !method.repeatable ? "The new plan is different. The computer was so busy that a search had to be stopped early."
            : "The new plan is different. This can happen if this one was made on another kind of computer. Otherwise it is a fault, please report it."}</p>)}
        {state === "failed" && <p className="alert">The plan could not be made again. Please try again.</p>}
      </div>
    </>
  );
}

/** Shows what really ran for this plan. The planners write this record while they work. */
export function Method({ run, method }: { run: string; method?: Made }) {
  const mayPlan = useMe().can("plan");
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
      </> : <p className="note">This plan was made before Simulora kept a record of each step. Plan it again to get one. You can still check it now.</p>}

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

      {method?.fingerprints && <>
        <h2>Same input, same plan</h2>
        <p>The programs follow fixed steps and fixed random numbers. On the same installation, the same input always gives the same plan.
          Only the AI model in the chat can word things differently or choose other steps.</p>
        <dl className="prints">
          <div><dt>Fingerprint of the input</dt><dd><code>{method.fingerprints.input}</code></dd></div>
          <div><dt>Fingerprint of the plan and its simulation</dt><dd><code>{method.fingerprints.result}</code></dd></div>
          <div><dt>Fingerprint of the planning programs</dt><dd><code>{method.fingerprints.code}</code></dd></div>
        </dl>
        {!method.repeatable && <p className="alert">The computer was too busy and one search had to be stopped early. This plan keeps every rule, but it may come out differently next time.</p>}
        {mayPlan && <Repeat run={run} method={method} />}
      </>}

      <h2>The raw record</h2>
      <p>The exact input, the settings and log of every OR-Tools call, the simulation and the finished plan.</p>
      <RawRun run={run} />

      {method && <>
        <h2>The programs</h2>
        <ul className="tools">{method.tools.map((t) => (
          <li key={t.name}><a href={t.url} target="_blank" rel="noreferrer">{t.name}</a> {t.version} {t.role}.
            <small>By {t.maker}. Free to use, under the {t.licence} licence.</small></li>
        ))}</ul>
        {!method.ai_key_here && <p className="quiet">They ran in a separate part of Simulora that has no key for any AI model.</p>}
      </>}
    </div>
  );
}
