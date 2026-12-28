import { type FormEvent, useEffect, useState } from "react";
import { get, send } from "./api";
import { Readable } from "./Readable";
import type { DataSet, Kind_, SignIn, System } from "./types";

export interface Draft {
  id?: string; name: string; kind: string; url: string; host: string; port: string; tls: boolean; database: string; username: string;
  secret: string; sign_in: SignIn; description: string; paths: string; mapping: Record<string, DataSet>;
}
const SIGN_IN: SignIn = { how: "bearer", username: "", header: "", token_url: "", scope: "" };
export const NEW: Draft = { name: "", kind: "odoo", url: "", host: "", port: "", tls: true, database: "", username: "", secret: "",
  sign_in: SIGN_IN, description: "", paths: "", mapping: {} };
export const draftOf = (s: System): Draft => {
  const x = s.settings!;
  return { ...NEW, ...x, id: s.id, name: s.name, kind: s.kind, port: x.port ? String(x.port) : "", paths: x.paths.join("\n") };
};
/** Listed paths were chosen one by one, and the two fixed kinds read only what they name. */
export const mustChoose = (s: System) => !s.kind.startsWith("rest_") && s.kind !== "file" && !s.settings?.paths.length;

export function ConnectForm({ kinds, start, onDone }: { kinds: Kind_[]; start: Draft; onDone: (saved: System | null) => void }) {
  const [d, setD] = useState(start);
  const [busy, setBusy] = useState<"" | "test" | "save">("");
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const kind = kinds.find((k) => k.kind === d.kind)!;
  const needs = (x: string) => kind.needs.includes(x);
  const set = (change: Partial<Draft>) => { setD({ ...d, ...change }); setSaid(null); };
  const mapping = Object.keys(d.mapping).length ? d.mapping : kind.mapping;
  const remap = (name: string, change: Partial<DataSet>) => set({ mapping: { ...mapping, [name]: { ...mapping[name], ...change } } });
  const how = needs("sign_in") ? d.sign_in.how : "";
  const sign = (change: Partial<SignIn>) => set({ sign_in: { ...d.sign_in, ...change } });

  async function act(what: "test" | "save") {
    const only = (x: string, value: string) => (needs(x) ? value.trim() : "");
    const settings = { url: only("url", d.url), host: only("host", d.host), port: needs("host") && d.port ? Number(d.port) : null, tls: d.tls,
      database: only("database", d.database), username: only("username", d.username), mapping, sign_in: needs("sign_in") ? d.sign_in : SIGN_IN,
      description: d.kind === "rest" ? d.description.trim() : "",
      paths: d.kind === "rest" ? d.paths.split("\n").map((p) => p.trim()).filter(Boolean) : [] };
    const body = { id: d.id, name: d.name.trim() || kind.title, kind: d.kind, settings, secret: d.secret || undefined };
    setBusy(what);
    setSaid(null);
    try {
      if (what === "test") {
        const r = await send<{ ok: boolean; message: string }>("~/systems/test", body);
        setSaid({ ok: r.ok, text: r.message });
      } else onDone(await send<System>(d.id ? `~/systems/${d.id}` : "~/systems", body, d.id ? "PUT" : "POST"));
    } catch (error) {
      setSaid({ ok: false, text: (error as Error).message });
    } finally {
      setBusy("");
    }
  }
  const secret = needs("username") || how === "basic" ? "Password" : how === "oauth" ? "Client secret" : "Key";
  return (
    <form onSubmit={(e: FormEvent) => { e.preventDefault(); act("save"); }}>
      <h2>{d.id ? `Change ${start.name}` : "Connect a system"}</h2>
      <label>System<select value={d.kind} disabled={!!d.id} onChange={(e) => set({ kind: e.target.value, mapping: {} })}>
        {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.title}</option>)}</select></label>
      <label>Name<input value={d.name} maxLength={100} placeholder={kind.title} onChange={(e) => set({ name: e.target.value })} /></label>
      {needs("url") && <label>Address<input required type="url" value={d.url} placeholder="https://" onChange={(e) => set({ url: e.target.value })} /></label>}
      {needs("host") && <>
        <label>Server<input required value={d.host} placeholder="db.example.org" spellCheck={false} onChange={(e) => set({ host: e.target.value })} /></label>
        <label>Port<input type="number" min={1} max={65535} value={d.port} placeholder={d.kind === "sqlserver" ? "1433" : "5432"} onChange={(e) => set({ port: e.target.value })} /></label>
        <label className="tick"><input type="checkbox" checked={d.tls} onChange={(e) => set({ tls: e.target.checked })} /><span>Only connect if it is encrypted and the certificate is valid</span></label></>}
      {needs("database") && <label>Database<input required value={d.database} spellCheck={false} onChange={(e) => set({ database: e.target.value })} /></label>}
      {needs("sign_in") && <label>Sign-in<select value={how} onChange={(e) => sign({ how: e.target.value as SignIn["how"] })}>
        <option value="bearer">Key or token</option><option value="header">Key in a named header</option><option value="basic">User name and password</option>
        <option value="oauth">Client id and secret (OAuth)</option><option value="none">None</option></select></label>}
      {how === "header" && <label>Name of the header<input required value={d.sign_in.header} placeholder="X-API-Key" spellCheck={false} onChange={(e) => sign({ header: e.target.value })} /></label>}
      {how === "oauth" && <label>Sign-in address<input required type="url" value={d.sign_in.token_url} placeholder="https://" onChange={(e) => sign({ token_url: e.target.value })} /></label>}
      {needs("username") && <label>User name<input required value={d.username} autoComplete="off" spellCheck={false} onChange={(e) => set({ username: e.target.value })} /></label>}
      {(how === "basic" || how === "oauth") && <label>{how === "oauth" ? "Client id" : "User name"}<input required value={d.sign_in.username} autoComplete="off" spellCheck={false} onChange={(e) => sign({ username: e.target.value })} /></label>}
      {how === "oauth" && <label>Scope, if needed<input value={d.sign_in.scope} spellCheck={false} onChange={(e) => sign({ scope: e.target.value })} /></label>}
      {how !== "none" && <label>{secret}<input type="password" autoComplete="new-password" required={!d.id} value={d.secret}
        placeholder={d.id ? "Leave empty to keep the stored one" : ""} onChange={(e) => set({ secret: e.target.value })} /></label>}
      <p className="quiet">Use an account that can only read. Nothing is ever changed in your system, and the AI model never sees the password.</p>
      {d.kind === "rest" && (
        <details>
          <summary>If it does not describe itself</summary>
          <p className="quiet">Many services publish a description called openapi.json, which is found by itself. If yours has it elsewhere, or has none, say so here.</p>
          <label>Address of the description<input value={d.description} placeholder="openapi.json" spellCheck={false} onChange={(e) => set({ description: e.target.value })} /></label>
          <label>Or the paths to read, one per line<textarea rows={4} value={d.paths} placeholder={"/orders\n/employees"} spellCheck={false} onChange={(e) => set({ paths: e.target.value })} /></label>
        </details>
      )}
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
        <button type="button" disabled={!!busy || !(needs("host") ? d.host : d.url)} onClick={() => act("test")}>{busy === "test" ? "Testing" : "Test connection"}</button>
        <button className="primary" disabled={!!busy}>{busy === "save" ? "Saving" : "Save"}</button>
        <button type="button" disabled={!!busy} onClick={() => onDone(null)}>Cancel</button>
      </div>
      <div aria-live="polite">{said && <p className={said.ok ? "good" : "alert"}>{said.text}</p>}</div>
    </form>
  );
}

/** Connecting from start to finish: sign in, then choose what may be read. */
export function ConnectSystem({ onDone }: { onDone: (name: string | null) => void }) {
  const [kinds, setKinds] = useState<Kind_[]>([]);
  const [made, setMade] = useState<System | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => { get<Kind_[]>("~/systems/kinds").then(setKinds).catch((e: Error) => setProblem(e.message)); }, []);
  if (problem) return <p className="alert" role="alert">{problem}</p>;
  if (made) return <Readable system={made} onDone={() => onDone(made.name)} />;
  return kinds.length === 0 ? null
    : <ConnectForm kinds={kinds} start={NEW} onDone={(s) => (s && mustChoose(s) ? setMade(s) : onDone(s && s.name))} />;
}
