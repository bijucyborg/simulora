import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Composer } from "./Composer";
import { ConnectSystem } from "./Connect";
import { useLink, useMe } from "./me";
import { RawAnswer } from "./Raw";
import type { How, Message, ModelState } from "./types";
import { UploadFile } from "./Upload";

export interface Pending { text: string; steps: string[]; busy: boolean; began: number; problem?: string }

/** What was really done for an answer. The service writes this down; the AI model cannot change it. */
function HowIt({ how, conversation, place }: { how: How; conversation: string; place: number }) {
  const { can } = useMe();
  return (
    <details className="how">
      <summary>How I got this answer</summary>
      {how.steps.length > 0
        ? <ol>{how.steps.map((s, i) => <li key={i}><span>{s.did}{s.corrected && " (refused, then corrected)"}</span><small>{s.by}{s.seconds >= 1 && `, ${Math.round(s.seconds)} s`}</small></li>)}</ol>
        : <p>No plan was made or read for this answer.</p>}
      <p>{how.numbers_checked > 0 ? `I looked up ${how.numbers_checked === 1 ? "the number" : `all ${how.numbers_checked} numbers`} in this answer in the results and in what you wrote. ` : ""}
        The AI model {how.model} chose the steps and wrote the text. It did not calculate the plan.</p>
      <small>{how.model_calls} {how.model_calls === 1 ? "request" : "requests"} to the AI model{how.tokens > 0 && `, ${how.tokens.toLocaleString("en")} tokens`}</small>
      {how.recorded && can("plan") && <RawAnswer conversation={conversation} place={place} />}
    </details>
  );
}

/** Data is missing: bring it in without leaving the chat. Passwords go to the service, never into the conversation. */
function BringData({ onAsk, onSystems }: { onAsk: (text: string) => void; onSystems: () => void }) {
  const { can } = useMe();
  const link = useLink();
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const done = (text: string) => { onSystems(); onAsk(text); };
  if (open) return <div className="card"><ConnectSystem onDone={(name) => { setOpen(false); if (name) done(`I connected ${name}.`); }} /></div>;
  return (
    <div className="card">
      <p>An Excel or CSV file is enough to start.</p>
      <div className="actions">
        {can("upload") && <UploadFile primary onDone={(name) => done(`I uploaded ${name}.`)} />}
        {can("connect") ? <button onClick={() => setOpen(true)}>Connect a system</button>
          : <button onClick={() => navigator.clipboard.writeText(`${location.origin}/${link("/systems")}`).then(() => setCopied(true)).catch(() => undefined)}>
            {copied ? "Link copied" : "Copy a link for your Integrator"}</button>}
      </div>
      {!can("connect") && <p className="quiet">Systems are connected by an Integrator or Admin of this workspace. Send them the link.</p>}
    </div>
  );
}

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return <span className="quiet" aria-hidden="true">{Math.max(0, Math.round((now - since) / 1000))} s</span>;
}

export function Chat({ id, messages, pending, model, suggestions, onAsk, onStop, onSystems }: {
  id: string; messages?: Message[]; pending?: Pending; model: ModelState | null; suggestions: string[];
  onAsk: (text: string) => void; onStop: () => void; onSystems: () => void;
}) {
  const { can, person, workspace } = useMe();
  const link = useLink();
  const end = useRef<HTMLDivElement>(null);
  const asked = useRef<HTMLElement>(null);
  const waiting = !!pending;
  useEffect(() => { // Follow the work, then show the answer from its beginning.
    if (waiting) end.current?.scrollIntoView({ block: "end" });
    else asked.current?.scrollIntoView({ block: "start" });
  }, [messages?.length, pending?.steps.length, pending?.busy, waiting]);
  const off = model !== null && !model.configured;
  return (
    <section className="chat" aria-label="Chat">
      <div className="log" aria-live="polite">
        {messages === undefined && <div className="skeleton" role="status" aria-label="Loading the conversation" />}
        {messages?.length === 0 && !pending && (
          <div className="hint">
            <h2>{can("plan") ? "Ask about this plan" : "No questions yet"}</h2>
            {can("plan") && <p>Ask why it looks this way, or what happens if something changes. A change makes a new version. The plan you see now stays.</p>}
            {!off && can("plan") && <ul>{suggestions.map((q) => <li key={q}><button onClick={() => onAsk(q)}>{q}</button></li>)}</ul>}
          </div>
        )}
        {messages?.map((m, i) => (
          <article key={i} ref={m.role === "user" ? asked : undefined} className={m.role} aria-label={m.role === "user" ? "You" : "Assistant"}>
            {m.role === "user" ? <>{m.by && m.by !== person.name && <small>{m.by}</small>}<p>{m.text}</p></> : (
              <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]} components={{
                table: ({ node: _, ...props }) => <div className="scroll" tabIndex={0} role="region" aria-label="Table"><table {...props} /></div>,
                a: ({ node: _, ...props }) => <a {...props} target="_blank" rel="noreferrer" />,
              }}>{m.text}</Markdown>
            )}
            {!!m.unverified_numbers?.length &&
              <p className="alert">Check these numbers. They did not come from a plan: {m.unverified_numbers.join(", ")}</p>}
            {!!m.assumed?.length && (
              <div className="note filled"><strong>Nobody gave me these values, so I filled them in</strong>
                <ul>{m.assumed.map((a) => <li key={a}>{a}</li>)}</ul>
                <p>They are marked under “What it assumes”. Correct them there or tell me here.</p></div>)}
            {!!m.found?.length && <div className="note found"><strong>What I found</strong><ul>{m.found.map((f) => <li key={f}>{f}</li>)}</ul></div>}
            {!!m.steps?.length && <details className="how"><summary>Under the hood</summary>
              <ul className="steps">{m.steps.map((x) => <li key={x}>{x}</li>)}</ul>
              <p>Simulora wrote these steps down from what it really does with your data.</p></details>}
            {m.connect && i === messages.length - 1 && !pending && can("plan") && <BringData onAsk={onAsk} onSystems={onSystems} />}
            {!!m.choices?.length && i === messages.length - 1 && !pending && can("plan") && (
              <div className="choices" role="group" aria-label="Answers">
                {[...m.choices, "Not sure, you choose"].map((c) => <button key={c} onClick={() => onAsk(c)}>{c}</button>)}
              </div>)}
            {m.how && <HowIt how={m.how} conversation={id} place={i} />}
          </article>
        ))}
        {pending && (
          <>
            <article className="user" aria-label="You"><p>{pending.text}</p></article>
            <div className="working">
              {pending.busy && <p><strong>Working on it</strong> <Elapsed since={pending.began} /></p>}
              <ol>{pending.steps.map((s, i) => <li key={i} data-now={pending.busy && i === pending.steps.length - 1}>{s}</li>)}</ol>
              {pending.problem && <p className="alert">{pending.problem} <button onClick={() => onAsk(pending.text)}>Try again</button></p>}
            </div>
          </>
        )}
        <div ref={end} />
      </div>
      {!can("plan") ? <p className="note">You can read this chat. To ask questions or change the plan, ask an admin for the role Planner.</p>
        : off ? <p className="note">To ask questions, {can("admin") ? <>first <a href={link("/settings")}>set up an AI model</a></> : "an admin must first set up an AI model"}.</p>
        : <Composer label="Your message" placeholder="Ask a question, or attach/drop a PDF, Word, Excel, or CSV file here."
            busy={pending?.busy} canUpload={can("upload")} onUploaded={onSystems} onAsk={onAsk} onStop={onStop} />}
      <p className="quiet shared">{workspace.personal ? "Only you can read this chat." : "Everyone in this workspace can read this chat."}</p>
    </section>
  );
}
