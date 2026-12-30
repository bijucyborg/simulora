import { type FormEvent, type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { App } from "./App";
import { enter, get, send } from "./api";
import { type Me, may, MeContext, ROLES, type Role, type Session } from "./me";

const text = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");
const REASONS: Record<string, string> = {
  "other-browser": "The company sign-in was started in another browser window. Please try again here.",
  cancelled: "The company sign-in was cancelled.",
  expired: "The company sign-in took too long. Please try again.",
  failed: "The company sign-in did not work. If it happens again, tell the owner of your organisation.",
  unknown: "Your company account is not known here yet. Ask an admin for an invitation link and open it.",
  taken: "This company account already belongs to someone else here.",
};

function Page({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="gate">
      <p className="brand"><img src="/icon.svg" alt="" width="28" height="28" />Simulora</p>
      <h1>{title}</h1>
      {children}
    </main>
  );
}

/** A form that shows what went wrong and cannot be sent twice. */
export function Form({ action, onSend, children, busyText = "One moment" }: {
  action: string; busyText?: string; onSend: (data: Record<string, string>) => Promise<unknown>; children: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  return (
    <form onSubmit={async (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
      setBusy(true);
      setProblem("");
      try { await onSend(data); } catch (error) { setProblem(text(error)); }
      setBusy(false);
    }}>
      {children}
      {problem && <p className="alert" role="alert">{problem}</p>}
      <div className="actions"><button className="primary" disabled={busy}>{busy ? busyText : action}</button></div>
    </form>
  );
}

export async function company(purpose: "sign_in" | "invite" | "connect", token = "") {
  location.href = (await send<{ url: string }>("/api/sso/start", { purpose, token })).url;
}

function CompanyButton({ label, purpose, token }: { label: string; purpose: "sign_in" | "invite"; token?: string }) {
  const [problem, setProblem] = useState("");
  return (
    <>
      <button onClick={() => company(purpose, token).catch((e) => setProblem(text(e)))}>Continue with {label}</button>
      {problem && <p className="alert" role="alert">{problem}</p>}
    </>
  );
}

const Email = () => <label>Email<input name="email" type="email" required maxLength={254} autoComplete="username" /></label>;
export const NewPassword = ({ label = "Password", name = "password" }) => (
  <label>{label}<input name={name} type="password" required minLength={12} maxLength={200} autoComplete="new-password" />
    <small>At least 12 characters. A short sentence works well.</small></label>
);

function SignIn({ session, reason, onIn }: { session: Session; reason?: string; onIn: () => Promise<void> }) {
  return (
    <Page title="Sign in">
      {reason && <p className="note" role="status">{reason}</p>}
      {session.sso && <><CompanyButton label={session.sso} purpose="sign_in" /><p className="quiet">Or with your email:</p></>}
      <Form action="Sign in" onSend={(d) => send("/api/sign-in", d).then(onIn)}>
        <Email />
        <label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
      </Form>
      <p className="quiet">Forgotten your password, or no account yet? Ask an admin of your workspace for a link.</p>
    </Page>
  );
}

function Setup({ onIn }: { onIn: () => Promise<void> }) {
  return (
    <Page title="Create the first account">
      <p>You will own this installation. You can invite others afterwards. You get a workspace of your own and one for your team.</p>
      <Form action="Create account" onSend={(d) => send("/api/setup", d).then(onIn)}>
        <label>Setup code<input name="code" required spellCheck={false} autoComplete="off" />
          <small>It is in the log of the service: <code>docker compose logs api</code></small></label>
        <label>Your name<input name="name" required maxLength={100} autoComplete="name" /></label>
        <Email />
        <NewPassword />
      </Form>
    </Page>
  );
}

function UseLink({ token, session, onDone }: { token: string; session: Session; onDone: (workspace?: string) => Promise<void> }) {
  const [link, setLink] = useState<{ kind: "invite" | "reset"; workspace?: string; role?: Role; email?: string } | null>(null);
  const [problem, setProblem] = useState("");
  const [existing, setExisting] = useState(false);
  useEffect(() => { send<typeof link>("/api/links/look", { token }).then(setLink).catch((e) => setProblem(text(e))); }, [token]);
  const use = (data: Record<string, string>) => send<{ workspace_id: string | null }>("/api/links/use", { token, ...data })
    .then((r) => onDone(r.workspace_id ?? undefined));
  if (problem) return <Page title="This link does not work"><p>{problem}</p><p><a href="#/">Go to the start page</a></p></Page>;
  if (!link) return <Page title="One moment"><div className="skeleton" role="status" aria-label="Loading" /></Page>;
  if (link.kind === "reset") return (
    <Page title="Choose a new password">
      <p>For {link.email}. You will be signed out everywhere else.</p>
      <Form action="Save and sign in" onSend={use}><NewPassword label="New password" /></Form>
    </Page>
  );
  const about = <p>You are invited as <strong>{ROLES[link.role!][0]}</strong>: {may(link.role!)}.</p>;
  if (session.person) return (
    <Page title={`Join ${link.workspace}`}>{about}
      <p className="quiet">You are signed in as {session.person.name}.</p>
      <Form action="Join" onSend={() => use({})}>{null}</Form></Page>
  );
  return (
    <Page title={`Join ${link.workspace}`}>{about}
      {session.sso && <><CompanyButton label={session.sso} purpose="invite" token={token} /><p className="quiet">Or with your email:</p></>}
      {existing ? (
        <Form key="old" action="Sign in and join" onSend={async (d) => { await send("/api/sign-in", d); await use({}); }}>
          <Email /><label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
        </Form>
      ) : (
        <Form key="new" action="Create account and join" onSend={use}>
          <label>Your name<input name="name" required maxLength={100} autoComplete="name" /></label><Email /><NewPassword />
        </Form>
      )}
      <button className="plain" onClick={() => setExisting(!existing)}>{existing ? "I do not have an account yet" : "I already have an account"}</button>
    </Page>
  );
}

export function NewWorkspace({ onMade }: { onMade: (id: string) => Promise<void> }) {
  return (
    <Form action="Create workspace" onSend={(d) => send<{ id: string }>("/api/workspaces", d).then((w) => onMade(w.id))}>
      <label>Name<input name="name" required maxLength={100} placeholder="Such as a site or a team" /></label>
    </Form>
  );
}

const LAST = "last-workspace";
/** Where people start: with their team, otherwise in their own workspace. */
const home = (s: Session | null) => s?.workspaces.find((w) => !w.personal) ?? s?.workspaces[0];
const parts = () => location.hash.split("/").slice(1);

export function Gate() {
  const [session, setSession] = useState<Session | null>(null);
  const [problem, setProblem] = useState("");
  const [at, setAt] = useState(parts);
  const load = useCallback(async () => {
    try {
      setSession(await get<Session>("/api/session"));
      setProblem("");
    } catch (error) {
      setProblem(text(error));
    }
  }, []);
  useEffect(() => {
    load();
    const follow = () => setAt(parts());
    addEventListener("hashchange", follow);
    addEventListener("signed-out", load);
    return () => { removeEventListener("hashchange", follow); removeEventListener("signed-out", load); };
  }, [load]);

  const wanted = at[0] === "w" ? at[1] : undefined;
  const last = localStorage.getItem(LAST);
  const workspace = session?.workspaces.find((w) => w.id === (wanted ?? last)) ?? (wanted ? undefined : home(session));
  const special = at[0] === "link" || at[0] === "sso";
  useEffect(() => { // Addresses without a workspace lead to the one used last.
    if (!workspace || special) return;
    localStorage.setItem(LAST, workspace.id);
    if (!wanted) location.replace(`#/w/${workspace.id}/${at.filter(Boolean).join("/")}`);
  }, [workspace, wanted, special, at]);
  const me = useMemo<Me | null>(() => session?.person && workspace ? {
    person: session.person, workspace, workspaces: session.workspaces, sso: session.sso, can: (r) => workspace.rights.includes(r), reload: load,
  } : null, [session, workspace, load]);

  const go = async (id?: string) => { location.hash = id ? `/w/${id}/` : "/"; await load(); };
  if (problem) return <Page title="Not available"><p className="alert" role="alert">{problem}</p><button onClick={load}>Try again</button></Page>;
  if (!session) return <Page title="One moment"><div className="skeleton" role="status" aria-label="Loading" /></Page>;
  if (at[0] === "link" && at[1]) return <UseLink key={at[1]} token={at[1]} session={session} onDone={go} />;
  if (session.setup) return <Setup onIn={load} />;
  const reason = at[0] === "sso" ? REASONS[at[1]] : undefined;
  if (!session.person) return <SignIn session={session} reason={reason} onIn={async () => { if (at[0] === "sso") location.hash = "/"; await load(); }} />;
  if (reason) return <Page title="Company account"><p>{reason}</p><p><a href="#/">Continue</a></p></Page>;
  if (!me) return (
    <Page title={wanted ? "You cannot open this workspace" : "No workspace yet"}>
      <p>{wanted ? "It does not exist, or you are not a member. Ask one of its admins for an invitation." : "Ask an admin for an invitation link."}</p>
      {session.workspaces.length > 0 && <p><a href={`#/w/${home(session)!.id}/`}>Go to {home(session)!.name}</a></p>}
      <button onClick={() => send("/api/sign-out").then(() => go())}>Sign out</button>
    </Page>
  );
  enter(me.workspace.id);
  return <MeContext value={me}><App key={me.workspace.id} /></MeContext>;
}
