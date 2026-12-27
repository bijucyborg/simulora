import { type FormEvent, useCallback, useEffect, useState } from "react";
import { get, remove, send } from "./api";
import { useMe } from "./me";
import type { DataSet, Kind_, System } from "./types";

const ROLE = { erp: "ERP", workforce: "Workforce planner", transport: "TMS" };
interface Draft { id?: string; name: string; kind: string; url: string; database: string; username: string; secret: string; mapping: Record<string, DataSet> }
const NEW: Draft = { name: "", kind: "odoo", url: "", database: "", username: "", secret: "", mapping: {} };

function Form({ kinds, start, onDone }: { kinds: Kind_[]; start: Draft; onDone: (saved: boolean) => void }) {
  const [d, setD] = useState(start);
  const [busy, setBusy] = useState<"" | "test" | "save">("");
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const kind = kinds.find((k) => k.kind === d.kind)!;
  const set = (change: Partial<Draft>) => { setD({ ...d, ...change }); setSaid(null); };
  const mapping = Object.keys(d.mapping).length ? d.mapping : kind.mapping;
  const remap = (name: string, change: Partial<DataSet>) => set({ mapping: { ...mapping, [name]: { ...mapping[name], ...change } } });

  async function act(what: "test" | "save") {
    const settings = { url: d.url.trim(), mapping, database: kind.needs.includes("database") ? d.database.trim() : "",
      username: kind.needs.includes("username") ? d.username.trim() : "" };
    const body = { id: d.id, name: d.name.trim() || kind.title, kind: d.kind, settings, secret: d.secret || undefined };
    setBusy(what);
    setSaid(null);
    try {
      if (what === "test") {
        const r = await send<{ ok: boolean; message: string }>("~/systems/test", body);
        setSaid({ ok: r.ok, text: r.message });
      } else {
        await send(d.id ? `~/systems/${d.id}` : "~/systems", body, d.id ? "PUT" : "POST");
        onDone(true);
      }
    } catch (error) {
      setSaid({ ok: false, text: (error as Error).message });
    } finally {
      setBusy("");
    }
  }
  return (
    <form onSubmit={(e: FormEvent) => { e.preventDefault(); act("save"); }}>
      <h2>{d.id ? `Change ${start.name}` : "Connect a system"}</h2>
      <label>System<select value={d.kind} disabled={!!d.id} onChange={(e) => set({ kind: e.target.value, mapping: {} })}>
        {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.title}</option>)}</select></label>
      <label>Name<input value={d.name} maxLength={100} placeholder={kind.title} onChange={(e) => set({ name: e.target.value })} /></label>
      <label>Address<input required type="url" value={d.url} placeholder="https://" onChange={(e) => set({ url: e.target.value })} /></label>
      {kind.needs.includes("database") && <label>Database<input required value={d.database} spellCheck={false} onChange={(e) => set({ database: e.target.value })} /></label>}
      {kind.needs.includes("username") && <label>User name<input required value={d.username} autoComplete="off" spellCheck={false} onChange={(e) => set({ username: e.target.value })} /></label>}
      <label>{kind.needs.includes("username") ? "Password" : "Key"}<input type="password" autoComplete="new-password" required={!d.id} value={d.secret}
        placeholder={d.id ? "Leave empty to keep the stored one" : ""} onChange={(e) => set({ secret: e.target.value })} /></label>
      <p className="quiet">Use an account that can only read. Nothing is ever changed in your system.</p>
      {Object.keys(kind.mapping).length > 0 && (
        <details>
          <summary>What the system calls things</summary>
          <p className="quiet">Change these if your system uses other names. A dot reaches into a nested value.</p>
          {Object.entries(mapping).map(([name, spec]) => (
            <fieldset key={name} className="map"><legend>{name}</legend>
              <label>Path<input value={spec.path} spellCheck={false} onChange={(e) => remap(name, { path: e.target.value })} /></label>
              {Object.entries(spec.fields).map(([field, theirs]) => (
                <label key={field}>{field.replaceAll("_", " ")}<input value={theirs} spellCheck={false}
                  onChange={(e) => remap(name, { fields: { ...spec.fields, [field]: e.target.value } })} /></label>
              ))}</fieldset>
          ))}
        </details>
      )}
      <div className="actions">
        <button type="button" disabled={!!busy || !d.url} onClick={() => act("test")}>{busy === "test" ? "Testing" : "Test connection"}</button>
        <button className="primary" disabled={!!busy}>{busy === "save" ? "Saving" : "Save"}</button>
        <button type="button" disabled={!!busy} onClick={() => onDone(false)}>Cancel</button>
      </div>
      <div aria-live="polite">{said && <p className={said.ok ? "good" : "alert"}>{said.text}</p>}</div>
    </form>
  );
}

export function Systems({ onChanged }: { onChanged: () => void }) {
  const mayConnect = useMe().can("connect");
  const [kinds, setKinds] = useState<Kind_[]>([]);
  const [systems, setSystems] = useState<System[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [leaving, setLeaving] = useState("");
  const [problem, setProblem] = useState("");
  const load = useCallback(async () => {
    try {
      const [k, s] = await Promise.all([get<Kind_[]>("~/systems/kinds"), get<System[]>("~/systems")]);
      setKinds(k);
      setSystems(s);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const changed = async () => { await load(); onChanged(); };
  return (
    <section className="settings systems">
      <h1>Your systems</h1>
      <p>Plans can use what your business systems already know. Data is read when you make a plan, and never changed.</p>
      {problem && <p className="alert" role="alert">{problem}</p>}
      {systems === null && !problem && <div className="skeleton" role="status" aria-label="Loading" />}
      {systems?.length === 0 && !draft && <p className="note">Nothing is connected yet. Shift planning needs an ERP and a workforce planner. Load planning needs an ERP and a TMS.</p>}
      {!!systems?.length && (
        <ul className="examples">
          {systems.map((s) => (
            <li key={s.id}><div><h2>{s.name}</h2><p>{s.role === "erp" ? `${ROLE.erp}, ${s.title}` : s.title}{s.settings && `, ${new URL(s.settings.url).host}`}</p></div>
              {!mayConnect ? null : leaving === s.id ? (
                <div className="actions"><button onClick={async () => {
                  setLeaving("");
                  try { await remove(`~/systems/${s.id}`); await changed(); } catch (e) { setProblem((e as Error).message); }
                }}>Yes, disconnect</button><button onClick={() => setLeaving("")}>Keep</button></div>
              ) : (
                <div className="actions">
                  <button onClick={() => setDraft({ id: s.id, name: s.name, kind: s.kind, secret: "", ...s.settings! })}>Change<span className="hidden"> {s.name}</span></button>
                  <button onClick={() => setLeaving(s.id)}>Disconnect<span className="hidden"> {s.name}</span></button></div>
              )}</li>
          ))}
        </ul>
      )}
      {draft && kinds.length > 0 ? <Form key={draft.id ?? "new"} kinds={kinds} start={draft} onDone={async (saved) => { setDraft(null); if (saved) await changed(); }} />
        : systems && !mayConnect ? <p className="quiet">Only Integrators and Admins can connect or change systems.</p>
        : systems && <button className="primary" onClick={() => setDraft(NEW)}>Connect a system</button>}
    </section>
  );
}
