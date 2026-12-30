import { useCallback, useEffect, useRef, useState } from "react";
import { Account } from "./Account";
import { chat, get, send, timeZone } from "./api";
import { Chat, type Pending } from "./Chat";
import { Crash } from "./Crash";
import { NewWorkspace } from "./Gate";
import { Members } from "./Members";
import { ROLES, useLink, useMe } from "./me";
import { Settings } from "./Settings";
import { Start } from "./Start";
import { Systems } from "./Systems";
import { Tokens } from "./Tokens";
import type { Conversation, Message, ModelState, Pack, PackName, PlanWish, Scenario, System } from "./types";
import { madeAt } from "./units";
import { PlanView } from "./PlanView";

type Pane = "list" | "chat" | "plan";
const PAGES = ["settings", "tokens", "systems", "members", "account", "new-workspace"] as const;
/** Addresses look like #/w/<workspace>/c/<conversation>. */
const route = () => {
  const [, , , page, id] = location.hash.split("/");
  const known = PAGES.find((p) => p === page);
  return known ? { page: known } : page === "c" && id ? { page: "conversation" as const, id } : { page: "start" as const };
};
const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

export function App() {
  const me = useMe();
  const link = useLink();
  const [at, setAt] = useState(route);
  const [packs, setPacks] = useState<Pack[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [model, setModel] = useState<ModelState | null>(null);
  const [systems, setSystems] = useState<System[]>([]);
  const [problem, setProblem] = useState("");
  const [pane, setPane] = useState<Pane>("chat");
  const [messages, setMessages] = useState<Record<string, Message[]>>({});
  const [scenarios, setScenarios] = useState<Record<string, Scenario[]>>({});
  const [pending, setPending] = useState<Record<string, Pending>>({});
  const stops = useRef<Record<string, AbortController>>({});
  const id = at.page === "conversation" ? at.id : null;

  const guard = useCallback(async (work: () => Promise<unknown>) => {
    try {
      await work();
      setProblem("");
    } catch (error) {
      setProblem(message(error));
    }
  }, []);
  const loadList = useCallback(async () => setConversations(await get("~/conversations")), []);
  const loadModel = useCallback(async () => setModel(await get("~/model").catch(() => ({ configured: false })) as ModelState), []);
  const loadSystems = useCallback(async () => setSystems(await get("~/systems")), []);
  const loadScenarios = useCallback(async (c: string) => {
    const found = await get<Scenario[]>(`~/conversations/${c}/scenarios`);
    setScenarios((all) => ({ ...all, [c]: found }));
  }, []);
  const loadMessages = useCallback(async (c: string) => {
    const found = await get<{ messages: Message[] }>(`~/conversations/${c}`);
    setMessages((all) => ({ ...all, [c]: found.messages }));
  }, []);

  useEffect(() => {
    const follow = () => setAt(route());
    addEventListener("hashchange", follow);
    guard(async () => Promise.all([get<Pack[]>("/api/packs").then(setPacks), loadList(), loadModel(), loadSystems()]));
    return () => removeEventListener("hashchange", follow);
  }, [guard, loadList, loadModel, loadSystems]);

  useEffect(() => {
    if (id) guard(() => Promise.all([loadMessages(id), loadScenarios(id)]));
  }, [id, guard, loadMessages, loadScenarios]);

  // Follow plans that are being made, and whatever the assistant changes while it works.
  const working = id !== null && (!!pending[id]?.busy
    || !!scenarios[id]?.some((s) => s.run && ["queued", "running"].includes(s.run.status)));
  useEffect(() => {
    if (!working || !id) return;
    const timer = setInterval(() => loadScenarios(id).catch(() => undefined), 2000);
    return () => clearInterval(timer);
  }, [working, id, loadScenarios]);

  const go = (hash: string, next: Pane = "chat") => {
    location.hash = link(hash);
    setPane(next);
  };

  async function ask(text: string) {
    let target = id;
    try {
      if (!target) {
        target = (await send<{ id: string }>("~/conversations")).id;
        go(`/c/${target}`);
      }
    } catch (error) {
      return setProblem(message(error));
    }
    const c = target;
    const stop = (stops.current[c] = new AbortController());
    const update = (change: (p: Pending) => Pending) => setPending((all) => ({ ...all, [c]: change(all[c]) }));
    setPending((all) => ({ ...all, [c]: { text, steps: [], busy: true, began: Date.now() } }));
    try {
      await chat(c, text, (step) => update((p) => ({ ...p, steps: [...p.steps, step] })), stop.signal);
      await Promise.all([loadScenarios(c), loadList()]);
      const { messages: found } = await get<{ messages: Message[] }>(`~/conversations/${c}`);
      // Both at once, or the question would show twice for a moment.
      setMessages((all) => ({ ...all, [c]: found }));
      setPending(({ [c]: _, ...rest }) => rest);
    } catch (error) {
      update((p) => ({ ...p, busy: false, problem: stop.signal.aborted ? "Stopped." : message(error) }));
      loadScenarios(c).catch(() => undefined);
    }
  }

  const demo = (pack: PackName) => guard(async () => {
    const made = await send<{ conversation_id: string }>("~/demos", { pack });
    go(`/c/${made.conversation_id}`, "plan");
    await loadList();
  });

  const fromSystems = (wish: PlanWish) => guard(async () => {
    const made = await send<{ conversation_id: string }>("~/systems/plan", { ...wish, time_zone: timeZone() });
    go(`/c/${made.conversation_id}`, "plan");
    await loadList();
  });

  return (
    <div className="app" data-pane={pane}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        Skip to content
      </a>
      <nav className="side" aria-label="Conversations">
        <a className="brand" href={link("/")} onClick={() => setPane("chat")}><img src="/icon.svg" alt="" width="28" height="28" />Simulora</a>
        {me.workspaces.length > 1 ? (
          <label className="which"><span className="hidden">Workspace</span>
            <select value={me.workspace.id} onChange={(e) => { location.hash = `/w/${e.target.value}/`; }}>
              {me.workspaces.filter((w) => w.personal).map((w) => <option key={w.id} value={w.id}>{w.name} (only you)</option>)}
              <optgroup label="Teams">{me.workspaces.filter((w) => !w.personal).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</optgroup>
            </select></label>
        ) : <p className="which">{me.workspace.name}</p>}
        {me.person.may_make_workspaces && <a className="more" href={link("/new-workspace")} onClick={() => setPane("chat")}>New team workspace</a>}
        {me.can("plan") && <button className="primary" onClick={() => go("/")}>New plan</button>}
        <ul>
          {conversations.map((c) => (
            <li key={c.id}>
              <a href={link(`/c/${c.id}`)} aria-current={c.id === id ? "page" : undefined} onClick={() => setPane("chat")}
                title={c.title}>{c.title}<small>{madeAt(c.created_at)}</small></a>
            </li>
          ))}
        </ul>
        <a className="foot" href={link("/systems")} aria-current={at.page === "systems" ? "page" : undefined}
          onClick={() => setPane("chat")}>
          <strong>Your systems</strong>
          <span>{systems.length === 0 ? "None connected" : `${systems.length} connected`}</span>
        </a>
        {me.can("admin") && <>
          <a className="foot" href={link("/settings")} aria-current={at.page === "settings" ? "page" : undefined}
            onClick={() => setPane("chat")}>
            <strong>AI model</strong>
            <span>{model === null ? "Checking" : model.configured ? model.choice?.model : "Not set up yet"}</span>
          </a>
          <a className="foot" href={link("/tokens")} aria-current={at.page === "tokens" ? "page" : undefined}
            onClick={() => setPane("chat")}>
            <strong>API keys &amp; MCP</strong>
            <span>SDK and AI agents</span>
          </a>
          {!me.workspace.personal && <a className="foot" href={link("/members")} aria-current={at.page === "members" ? "page" : undefined}
            onClick={() => setPane("chat")}><strong>Members</strong><span>Invite people, set roles</span></a>}</>}
        <a className="foot" href={link("/account")} aria-current={at.page === "account" ? "page" : undefined}
          onClick={() => setPane("chat")}><strong>{me.person.name}</strong><span>{me.workspace.personal ? "Your account" : ROLES[me.workspace.role][0]}</span></a>
      </nav>
      <div className="panes" role="group" aria-label="Show">
        {(["list", "chat", "plan"] as const).map((p) => (
          <button key={p} aria-pressed={pane === p} disabled={p === "plan" && !(id && scenarios[id]?.length)}
            onClick={() => setPane(p)}>{{ list: "All plans", chat: "Chat", plan: "Plan" }[p]}</button>
        ))}
      </div>
      <main id="main" tabIndex={-1} data-split={!!(id && scenarios[id]?.length)}>
        {problem && <p className="alert" role="alert">{problem} <button onClick={() => setProblem("")}>Dismiss</button></p>}
        <Crash key={`${at.page}/${id}`}>
        {at.page === "account" && <Account />}
        {at.page === "members" && me.can("admin") && !me.workspace.personal && <Members />}
        {at.page === "new-workspace" && <section className="settings">
          <h1>New team workspace</h1>
          <p>For a team, a site or a customer. It has its own plans, chats, connections and AI model. You become its admin and can then invite people.</p>
          <NewWorkspace onMade={async (made) => { await me.reload(); location.hash = `/w/${made}/members`; }} />
        </section>}
        {at.page === "settings" && me.can("admin") && <Settings model={model} onSaved={loadModel} />}
        {at.page === "tokens" && me.can("admin") && <Tokens />}
        {at.page === "systems" && <Systems onChanged={() => guard(loadSystems)} />}
        {at.page === "start" && <Start packs={packs} model={model} systems={systems} onPlan={fromSystems} onSystems={() => guard(loadSystems)} onAsk={ask} onDemo={demo} />}
        {id && <Chat key={id} id={id} onSystems={() => guard(loadSystems)} messages={messages[id]} pending={pending[id]} model={model} onAsk={ask}
          onStop={() => stops.current[id]?.abort()}
          suggestions={packs.find((p) => p.name === scenarios[id]?.[0]?.pack)?.questions ?? []} />}
        {id && !!scenarios[id]?.length &&
          <PlanView key={`w${id}`} scenarios={scenarios[id]} busy={!!pending[id]?.busy} reload={() => loadScenarios(id)} />}
        </Crash>
      </main>
    </div>
  );
}
