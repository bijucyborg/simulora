import { useCallback, useEffect, useState } from "react";
import { get, remove, send } from "./api";
import { company, Form, NewPassword, NewWorkspace } from "./Gate";
import { may, ROLES, useMe } from "./me";

interface Sso { settings: { issuer: string; client_id: string; label: string } | null; has_secret: boolean; return_address: string }

function CompanySignIn() {
  const me = useMe();
  const [sso, setSso] = useState<Sso | null>(null);
  const [said, setSaid] = useState("");
  const load = useCallback(() => get<Sso>("/api/sso").then(setSso).catch((e: Error) => setSaid(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!sso) return null;
  return (
    <details>
      <summary>Company sign-in<small>{sso.settings ? "On" : "Off"}</small></summary>
      <p className="quiet">For Microsoft Entra, Google, Okta, Keycloak and others that speak OpenID Connect. Register or-simul there with this return address:</p>
      <p><code>{sso.return_address}</code></p>
      <Form key={JSON.stringify(sso.settings)} action="Check and save" onSend={async (d) => {
        await send("/api/sso", { ...d, secret: d.secret || undefined }, "PUT");
        await Promise.all([load(), me.reload()]);
        setSaid("Saved. New people still need an invitation.");
      }}>
        <label>Address of the sign-in service (issuer)<input name="issuer" type="url" required defaultValue={sso.settings?.issuer} placeholder="https://" /></label>
        <label>Client ID<input name="client_id" required spellCheck={false} defaultValue={sso.settings?.client_id} /></label>
        <label>Client secret<input name="secret" type="password" autoComplete="off" placeholder={sso.has_secret ? "Leave empty to keep the stored one" : ""} /></label>
        <label>Name on the button<input name="label" required maxLength={100} defaultValue={sso.settings?.label ?? "Company account"} /></label>
      </Form>
      {said && <p className="good" role="status">{said}</p>}
      {sso.settings && <button onClick={() => remove("/api/sso").then(load).then(me.reload)}>Turn off company sign-in</button>}
    </details>
  );
}

export function Account() {
  const me = useMe();
  const [said, setSaid] = useState("");
  const [problem, setProblem] = useState("");
  const leave = () => send("~/leave").then(async () => { location.hash = "/"; await me.reload(); }).catch((e: Error) => setProblem(e.message));
  return (
    <section className="settings">
      <h1>{me.person.name}</h1>
      <p>{me.person.email ?? "Company account"}{me.person.owner && ". You own this installation"}. In {me.workspace.name} you are {ROLES[me.workspace.role][0]}: {may(me.workspace.role)}.</p>
      {problem && <p className="alert" role="alert">{problem}</p>}
      <div className="actions spaced">
        <button onClick={() => send("/api/sign-out").then(async () => { location.hash = "/"; await me.reload(); })}>Sign out</button>
        <button onClick={leave}>Leave {me.workspace.name}</button>
        {me.sso && !me.person.has_sso && <button onClick={() => company("connect").catch((e: Error) => setProblem(e.message))}>Connect {me.sso}</button>}
      </div>
      {me.person.has_password && (
        <details><summary>Change your password</summary>
          <Form action="Change password" onSend={async (d) => { await send("/api/me/password", d); setSaid("Changed. Other browsers were signed out."); }}>
            <label>Current password<input name="current" type="password" required autoComplete="current-password" /></label>
            <NewPassword label="New password" name="new" /></Form>
          {said && <p className="good" role="status">{said}</p>}</details>
      )}
      {me.person.owner && <>
        <details><summary>New workspace</summary>
          <p className="quiet">For another site, team or customer. Plans, chats, connections and the AI model are kept apart.</p>
          <NewWorkspace onMade={async (id) => { await me.reload(); location.hash = `/w/${id}/`; }} /></details>
        <CompanySignIn /></>}
    </section>
  );
}
