import { useState } from "react";
import { Composer } from "./Composer";
import { FromSystems } from "./FromSystems";
import { useLink, useMe } from "./me";
import type { ModelState, Pack, PackName, PlanWish, System } from "./types";

export function Start({ packs, model, systems, onAsk, onDemo, onPlan, onSystems }: {
  onSystems: () => void;
  systems: System[]; onPlan: (wish: PlanWish) => Promise<void>; packs: Pack[]; model: ModelState | null; onAsk: (text: string) => void; onDemo: (pack: PackName) => Promise<void>;
}) {
  const { can } = useMe();
  const link = useLink();
  const [opening, setOpening] = useState<string | null>(null);
  const off = model !== null && !model.configured;
  if (!can("plan")) return (
    <section className="start">
      <h1>Plans of this workspace</h1>
      <p>Choose a plan from the list to see it, its assumptions and its chat.{can("connect") && <> You can also <a href={link("/systems")}>connect business systems</a> for the planners.</>}</p>
      <p className="quiet">To make plans yourself, ask an admin for the role Planner.</p>
    </section>
  );
  return (
    <section className="start">
      <h1>What do you need to plan?</h1>
      <p>Describe it the way you would to a colleague—or attach a PDF case study, Word brief, Excel, or CSV file right in the box below.</p>
      <Composer
        label="Describe what you need to plan"
        disabled={off}
        canUpload={can("upload")}
        onUploaded={onSystems}
        onAsk={onAsk}
        placeholder="We have 6 packers and need 400 kits by Friday. Who should work when?"
      />
      {off && <p className="note">To use the chat, {can("admin") ? <>first <a href={link("/settings")}>set up an AI model</a></> : "an admin must first set up an AI model"}. The examples below work without one.</p>}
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
