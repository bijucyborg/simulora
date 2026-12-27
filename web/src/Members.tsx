import { useCallback, useEffect, useState } from "react";
import { get, remove, send } from "./api";
import { Form } from "./Gate";
import { ROLES, type Role, useMe } from "./me";
import { madeAt } from "./units";

interface Member { id: string; name: string; email: string | null; role: Role }
interface Found { members: Member[]; invitations: { id: string; role: Role; expires_at: string }[] }

/** A link that is shown only once. */
function OneLink({ token, about }: { token: string; about: string }) {
  const [copied, setCopied] = useState(false);
  const url = `${location.origin}/#/link/${token}`;
  return (
    <div className="note once" role="status">
      <p>{about}</p>
      <input readOnly aria-label="Link" value={url} onFocus={(e) => e.target.select()} />
      <button onClick={() => navigator.clipboard.writeText(url).then(() => setCopied(true)).catch(() => undefined)}>{copied ? "Copied" : "Copy link"}</button>
    </div>
  );
}

export function Members() {
  const me = useMe();
  const [found, setFound] = useState<Found | null>(null);
  const [log, setLog] = useState<{ who: string; what: string; at: string }[]>([]);
  const [problem, setProblem] = useState("");
  const [link, setLink] = useState<{ token: string; about: string } | null>(null);
  const [leaving, setLeaving] = useState("");
  const load = useCallback(async () => {
    const [members, activity] = await Promise.all([get<Found>("~/members"), get<typeof log>("~/activity")]);
    setFound(members);
    setLog(activity);
  }, []);
  const act = async (work: () => Promise<unknown>) => {
    setProblem("");
    setLink(null); // so that nobody copies the previous one
    try { await work(); await load(); } catch (e) { setProblem((e as Error).message); await load().catch(() => undefined); }
  };
  useEffect(() => { load().catch((e: Error) => setProblem(e.message)); }, [load]);
  return (
    <section className="settings members">
      <h1>{me.workspace.name}</h1>
      <p>Members see all plans and chats of this workspace, and nothing from other workspaces.</p>
      {problem && <p className="alert" role="alert">{problem}</p>}
      {!found && !problem && <div className="skeleton" role="status" aria-label="Loading" />}
      <h2>Members</h2>
      <ul className="examples">{found?.members.map((m) => (
        <li key={m.id}>
          <div><h3>{m.name}{m.id === me.person.id && " (you)"}</h3><p className="quiet">{m.email ?? "Company account"}</p></div>
          {leaving === m.id ? (
            <div className="actions"><button onClick={() => { setLeaving(""); act(() => remove(`~/members/${m.id}`)); }}>Yes, remove</button>
              <button onClick={() => setLeaving("")}>Keep</button></div>
          ) : (
            <div className="actions">
              <select aria-label={`Role of ${m.name}`} value={m.role} onChange={(e) => act(async () => {
                await send(`~/members/${m.id}`, { role: e.target.value }, "PUT");
                if (m.id === me.person.id) await me.reload();
              })}>{Object.entries(ROLES).map(([k, [name]]) => <option key={k} value={k}>{name}</option>)}</select>
              {m.id !== me.person.id && <>
                {m.email && me.person.owner && <button onClick={() => act(async () => {
                  const made = await send<{ token: string }>(`~/members/${m.id}/new-password`);
                  setLink({ token: made.token, about: `Send this to ${m.name} only. With it, they choose a new password. It works once, for one day.` });
                })}>New password<span className="hidden"> for {m.name}</span></button>}
                <button onClick={() => setLeaving(m.id)}>Remove<span className="hidden"> {m.name}</span></button></>}
            </div>
          )}
        </li>
      ))}</ul>
      <h2>Invite someone</h2>
      <Form action="Create invitation link" onSend={(d) => act(async () => {
        const made = await send<{ token: string }>("~/invitations", { role: d.role });
        setLink({ token: made.token, about: "Send this link to one person. Whoever opens it first can join. It works once, for seven days." });
      })}>
        <fieldset className="roles"><legend>Role</legend>{Object.entries(ROLES).map(([k, [name, can]]) => (
          <label key={k}><input type="radio" name="role" value={k} defaultChecked={k === "planner"} /><span><strong>{name}</strong><small>{can}</small></span></label>
        ))}</fieldset>
      </Form>
      {link && <OneLink key={link.token} {...link} />}
      {!!found?.invitations.length && <>
        <h2>Open invitations</h2>
        <ul className="examples">{found.invitations.map((i) => (
          <li key={i.id}><div><h3>{ROLES[i.role][0]}</h3><p className="quiet">Until {madeAt(i.expires_at)}</p></div>
            <button onClick={() => act(() => remove(`~/invitations/${i.id}`))}>Withdraw</button></li>
        ))}</ul></>}
      <details><summary>What was changed</summary>
        <ul className="log-list">{log.map((a, i) => <li key={i}><span>{a.who} {a.what}</span><small>{madeAt(a.at)}</small></li>)}</ul>
        {!log.length && <p className="quiet">Nothing yet.</p>}</details>
      <details><summary>Rename or delete</summary>
        <Form action="Rename" onSend={(d) => send("~", { name: d.name }, "PATCH").then(me.reload)}>
          <label>New name<input name="name" required maxLength={100} defaultValue={me.workspace.name} /></label></Form>
        <Form action="Delete for good" onSend={async (d) => { await send("~", { name: d.confirm }, "DELETE"); location.hash = "/"; await me.reload(); }}>
          <p className="alert">This deletes all plans, chats and connections of this workspace. It cannot be undone.</p>
          <label>Type “{me.workspace.name}” to confirm<input name="confirm" required autoComplete="off" /></label></Form></details>
    </section>
  );
}
