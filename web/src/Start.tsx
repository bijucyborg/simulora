import { useState } from "react";
import { Composer } from "./Composer";
import { FromSystems } from "./FromSystems";
import type { ModelState, Pack, PackName, PlanWish, System } from "./types";

export function Start({ packs, model, systems, onAsk, onDemo, onPlan }: {
  systems: System[]; onPlan: (wish: PlanWish) => Promise<void>; packs: Pack[]; model: ModelState | null; onAsk: (text: string) => void; onDemo: (pack: PackName) => Promise<void>;
}) {
  const [opening, setOpening] = useState<string | null>(null);
  const off = model !== null && !model.configured;
  return (
    <section className="start">
      <h1>What do you need to plan?</h1>
      <p>Describe it the way you would to a colleague: who or what is available, what has to be done, and by when.</p>
      <Composer label="Describe what you need to plan" disabled={off} onAsk={onAsk}
        placeholder="We have 6 packers and need 400 kits by Friday. Who should work when?" />
      {off && <p className="note">To use the chat, first <a href="#/settings">set up an AI model</a>. The examples below work without one.</p>}
      <FromSystems systems={systems} onPlan={onPlan} />
      <h2>Or open a worked example</h2>
      <ul className="examples">
        {packs.map((p) => (
          <li key={p.name}>
            <div>
              <h3>{p.title}</h3>
              <p>{p.about}</p>
            </div>
            <button disabled={opening !== null} onClick={async () => {
              setOpening(p.name);
              await onDemo(p.name);
              setOpening(null);
            }}>{opening === p.name ? "Opening" : "Open example"}</button>
          </li>
        ))}
      </ul>
      <p className="quiet">The examples use invented data.</p>
    </section>
  );
}
