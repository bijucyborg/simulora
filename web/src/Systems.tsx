import { useCallback, useEffect, useState } from "react";
import { get, remove } from "./api";
import { ConnectForm, type Draft, draftOf, mustChoose, NEW } from "./Connect";
import { useMe } from "./me";
import { Readable } from "./Readable";
import type { Kind_, SavedData, System } from "./types";

const ROLE = { erp: "ERP", workforce: "Workforce planner", transport: "TMS", any: "" };
const place = (s: System) => (s.settings?.url ? new URL(s.settings.url).host : s.settings?.host);

export function Systems({ onChanged }: { onChanged: () => void }) {
  const { can } = useMe();
  const mayConnect = can("connect"), mayUpload = can("upload");
  const [kinds, setKinds] = useState<Kind_[]>([]);
  const [systems, setSystems] = useState<System[] | null>(null);
  const [saved, setSaved] = useState<SavedData[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [choosing, setChoosing] = useState<System | null>(null);
  const [leaving, setLeaving] = useState("");
  const [problem, setProblem] = useState("");
  const load = useCallback(async () => {
    try {
      const [k, s, d] = await Promise.all([get<Kind_[]>("~/systems/kinds"), get<System[]>("~/systems"), get<SavedData[]>("~/data-sets")]);
      setKinds(k);
      setSystems(s);
      setSaved(d);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const changed = async () => { await load(); onChanged(); };
  const drop = async (path: string) => {
    setLeaving("");
    try { await remove(path); await changed(); } catch (e) { setProblem((e as Error).message); }
  };
  const about = (s: System) => [s.role === "erp" ? `${ROLE.erp}, ${s.title}` : s.title, place(s)].filter(Boolean).join(", ");
  const reads = (s: System) => (s.kind === "document" ? "Document readable by the assistant in chat."
    : s.readable !== null ? `The assistant may read ${s.readable} kinds of records.`
    : s.explorable ? "" : "The assistant cannot search it until somebody chooses what may be read.");
  return (
    <section className="settings systems">
      <h1>Your systems</h1>
      <p>Connect live business systems so plans can read what they already know. Data is only read, never changed. To plan from an Excel or CSV file, attach it directly in the chat.</p>
      {problem && <p className="alert" role="alert">{problem}</p>}
      {systems === null && !problem && <div className="skeleton" role="status" aria-label="Loading" />}
      {systems?.length === 0 && !draft && <p className="note">No business systems are connected yet. Connect a system here, or attach an Excel or CSV file directly in the chat.</p>}
      {!!systems?.length && (
        <ul className="examples">
          {systems.map((s) => {
            const isUpload = s.kind === "file" || s.kind === "document";
            const mine = isUpload ? mayUpload : mayConnect;
            const [verb, path] = isUpload ? ["Remove", `~/files/${s.id}`] : ["Disconnect", `~/systems/${s.id}`];
            return (
              <li key={s.id}><div><h2>{s.name}</h2><p>{about(s)}</p>{reads(s) && <p className="quiet">{reads(s)}</p>}</div>
                {!mine ? null : leaving === s.id ? (
                  <div className="actions"><button onClick={() => drop(path)}>Yes, {verb.toLowerCase()}</button><button onClick={() => setLeaving("")}>Keep</button></div>
                ) : (
                  <div className="actions">
                    {!isUpload && mustChoose(s) && <button onClick={() => { setDraft(null); setChoosing(s); }}>What may be read<span className="hidden"> from {s.name}</span></button>}
                    {!isUpload && <button onClick={() => { setChoosing(null); setDraft(draftOf(s)); }}>Change<span className="hidden"> {s.name}</span></button>}
                    <button onClick={() => setLeaving(s.id)}>{verb}<span className="hidden"> {s.name}</span></button></div>
                )}</li>);
          })}
        </ul>
      )}
      {choosing ? <Readable key={choosing.id} system={choosing} onDone={async () => { setChoosing(null); await changed(); }} />
        : draft && kinds.length > 0 ? <ConnectForm key={draft.id ?? "new"} kinds={kinds} start={draft} onDone={async (s) => {
          setDraft(null);
          if (!s) return;
          await changed();
          if (mustChoose(s) && s.readable === null) setChoosing(s);
        }} />
        : systems && mayConnect && <div className="actions">
          <button className="primary" onClick={() => setDraft(NEW)}>Connect a system</button></div>}
      {systems && !mayConnect && <p className="quiet">Only Integrators and Admins can connect or change systems.</p>}
      {saved.length > 0 && <>
        <h2>Data the assistant knows how to find</h2>
        <p>Somebody confirmed these once. The next plan of the same kind reads fresh data in the same way.</p>
        {saved.map((d) => (
          <details key={d.id}><summary>{d.name}{!d.works && " (no longer works)"}</summary>
            <ul className="steps">{d.steps.map((x) => <li key={x}>{x}</li>)}</ul>
            {can("plan") && <button onClick={() => drop(`~/data-sets/${d.id}`)}>Forget this</button>}</details>))}
      </>}
    </section>
  );
}
