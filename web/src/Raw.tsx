import { useState } from "react";
import { get } from "./api";
import type { AnswerRecord, RawCall, RunRecord } from "./types";

const clock = (at: string) => new Date(at).toLocaleTimeString("en-GB");
const text = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value, null, 2));

function save(name: string, content: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: "application/json" }));
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Block({ title, value }: { title: string; value: unknown }) {
  return <><h4>{title}</h4><pre tabIndex={0} aria-label={title}>{text(value)}</pre></>;
}

/** Fetches a record when somebody asks for it: records can be large. */
function useRecord<T>(path: string) {
  const [record, setRecord] = useState<T | null>(null);
  const [state, setState] = useState<"" | "busy" | string>("");
  const load = async () => {
    setState("busy");
    try { setRecord(await get<T>(path)); setState(""); } catch (e) { setState((e as Error).message); }
  };
  return { record, load, busy: state === "busy", problem: state && state !== "busy" ? state : "" };
}

function Call({ call }: { call: RawCall }) {
  if (call.kind === "instructions") return (
    <details className="call"><summary><span><b>Start</b> Instructions given to the AI model</span><small>{clock(call.at)}</small></summary>
      <Block title="Instructions" value={call.text} /><Block title="Tools it may use" value={call.tools.join("\n")} /></details>
  );
  if (call.kind === "model") return (
    <details className="call"><summary>
      <span><b>AI model</b> {call.asked_for.length ? <>asked for <code>{call.asked_for.join(", ")}</code></> : "wrote text"}</span>
      <small>{clock(call.at)}, {call.seconds.toFixed(1)} s, {call.tokens_in.toLocaleString("en")} tokens in, {call.tokens_out.toLocaleString("en")} out</small></summary>
      {call.wrote ? <Block title="What it wrote" value={call.wrote} /> : <p>It wrote no text, it only asked for {call.asked_for.length === 1 ? "this tool" : "these tools"}. The arguments are in the next lines.</p>}</details>
  );
  return (
    <details className="call"><summary>
      <span><b>Software</b> ran <code>{call.tool}</code>{call.refused && " and refused"}</span>
      <small>{call.by}, {clock(call.at)}, {call.seconds.toFixed(1)} s</small></summary>
      {call.run_id && <p>Plan run <code>{call.run_id}</code>. Its solver log is under “How it was worked out”.</p>}
      <Block title="Arguments from the AI model" value={call.input} /><Block title="Result from the software" value={call.output} /></details>
  );
}

/** Every request to the AI model and every tool call behind one answer, in order. */
export function RawAnswer({ conversation, place }: { conversation: string; place: number }) {
  const { record, load, busy, problem } = useRecord<AnswerRecord>(`~/conversations/${conversation}/answers/${place}/record`);
  if (!record) return <><button onClick={load} disabled={busy}>{busy ? "Loading" : "Show every call"}</button>{problem && <p className="alert" role="alert">{problem}</p>}</>;
  return (
    <div className="raw">
      <p>In the order it happened. “AI model” lines are what the AI asked for. “Software” lines ran in Simulora, with exactly these arguments and results.</p>
      {record.calls.map((c, i) => <Call key={i} call={c} />)}
      <button onClick={() => save(`answer-${place}-calls.json`, record)}>Download as JSON</button>
    </div>
  );
}

/** What the planner was given, how OR-Tools was set up, what it printed, and what came back. */
export function RawRun({ run }: { run: string }) {
  const { record, load, busy, problem } = useRecord<RunRecord>(`~/runs/${run}/record`);
  if (!record) return <><button onClick={load} disabled={busy}>{busy ? "Loading" : "Show the raw record"}</button>{problem && <p className="alert" role="alert">{problem}</p>}</>;
  return (
    <div className="raw">
      <details className="call"><summary><span><b>Input</b> Everything the planner was given</span><small>{record.planner}</small></summary><Block title="Input" value={record.input} /></details>
      {record.solver_calls.flatMap((s) => s.raw.map((c, i) => (
        <details className="call" key={`${s.goal}${i}`}><summary><span><b>OR-Tools</b> {s.goal}</span><small>Call {i + 1} of {s.calls}</small></summary>
          <Block title="Settings" value={c.parameters} /><Block title="Log printed by OR-Tools" value={c.log} /></details>)))}
      {record.solver_calls.length === 0 && <p>This plan was made before Simulora kept the solver logs. Plan it again to get them.</p>}
      {!!record.output.reliability && <details className="call"><summary><span><b>SimPy</b> Settings and results of the simulation</span></summary>
        <Block title="Settings" value={record.simulation_settings ?? "The standard settings"} /><Block title="Results" value={record.output.reliability} /></details>}
      <details className="call"><summary><span><b>Output</b> The finished plan</span></summary><Block title="Plan" value={record.output.plan} /></details>
      <button onClick={() => save(`plan-${run.slice(0, 8)}-record.json`, record)}>Download as JSON</button>
    </div>
  );
}
