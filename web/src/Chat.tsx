import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Composer } from "./Composer";
import type { Message, ModelState } from "./types";

export interface Pending { text: string; steps: string[]; busy: boolean; began: number; problem?: string }

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return <span className="quiet" aria-hidden="true">{Math.max(0, Math.round((now - since) / 1000))} s</span>;
}

export function Chat({ messages, pending, model, suggestions, onAsk, onStop }: {
  messages?: Message[]; pending?: Pending; model: ModelState | null; suggestions: string[];
  onAsk: (text: string) => void; onStop: () => void;
}) {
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
            <h2>Ask about this plan</h2>
            <p>Ask why it looks this way, or what happens if something changes. A change makes a new version. The plan you see now stays.</p>
            {!off && <ul>{suggestions.map((q) => <li key={q}><button onClick={() => onAsk(q)}>{q}</button></li>)}</ul>}
          </div>
        )}
        {messages?.map((m, i) => (
          <article key={i} ref={m.role === "user" ? asked : undefined} className={m.role} aria-label={m.role === "user" ? "You" : "Assistant"}>
            {m.role === "user" ? <p>{m.text}</p> : (
              <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]} components={{
                table: ({ node: _, ...props }) => <div className="scroll" tabIndex={0} role="region" aria-label="Table"><table {...props} /></div>,
                a: ({ node: _, ...props }) => <a {...props} target="_blank" rel="noreferrer" />,
              }}>{m.text}</Markdown>
            )}
            {!!m.unverified_numbers?.length &&
              <p className="alert">Check these numbers. They did not come from a plan: {m.unverified_numbers.join(", ")}</p>}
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
      {off ? <p className="note">To ask questions, first <a href="#/settings">set up an AI model</a>.</p>
        : <Composer label="Your message" placeholder="What if two people are off sick?" busy={pending?.busy} onAsk={onAsk} onStop={onStop} />}
    </section>
  );
}
