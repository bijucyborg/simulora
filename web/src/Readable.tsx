import { useEffect, useState } from "react";
import { get, send } from "./api";

interface Kept { id: string; label: string; chosen: boolean }
const SHOWN = 200;

/** Which kinds of records the assistant may read. Before the first choice, common ones are suggested. */
export function Readable({ system, onDone }: { system: { id: string; name: string }; onDone: () => void }) {
  const [all, setAll] = useState<Kept[] | null>(null);
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    get<Kept[]>(`~/systems/${system.id}/collections`).then(setAll).catch((e: Error) => setProblem(e.message));
  }, [system.id]);
  const hits = (all ?? []).filter((c) => `${c.id} ${c.label}`.toLowerCase().includes(words.toLowerCase().trim()))
    .sort((a, b) => Number(b.chosen) - Number(a.chosen));
  const count = all?.filter((c) => c.chosen).length ?? 0;
  const set = (ids: Set<string>, chosen: boolean) => setAll(all!.map((c) => (ids.has(c.id) ? { ...c, chosen } : c)));
  return (
    <form className="readable" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try {
        await send(`~/systems/${system.id}/readable`, { collections: all!.filter((c) => c.chosen).map((c) => c.id) }, "PUT");
        onDone();
      } catch (error) {
        setProblem((error as Error).message);
        setBusy(false);
      }
    }}>
      <h2>What may be read from {system.name}?</h2>
      <p>The assistant can only find what you tick. It sees the names of fields and a few example values. Leave out anything about pay, health or accounts that planning does not need.</p>
      {problem && <p className="alert" role="alert">{problem}</p>}
      {!all && !problem && <div className="skeleton" role="status" aria-label="Reading what the system holds" />}
      {all && <>
        <label>Search<input type="search" value={words} onChange={(e) => setWords(e.target.value)} placeholder="order, stock, shift" /></label>
        <fieldset><legend>{count} of {all.length} ticked</legend>
          <ul>{hits.slice(0, SHOWN).map((c) => (
            <li key={c.id}><label><input type="checkbox" checked={c.chosen} onChange={(e) => set(new Set([c.id]), e.target.checked)} />
              <span>{c.label || c.id}{c.label && <small>{c.id}</small>}</span></label></li>))}</ul></fieldset>
        {hits.length > SHOWN && <p className="quiet">{hits.length - SHOWN} more. Search to find them.</p>}
        {hits.length === 0 && <p className="quiet">Nothing matches this search.</p>}
      </>}
      <div className="actions">
        <button className="primary" disabled={busy || !all || count === 0}>{busy ? "Saving" : "Allow these"}</button>
        {all && <button type="button" onClick={() => set(new Set(all.map((c) => c.id)), false)}>Untick all</button>}
        <button type="button" onClick={onDone}>Later</button>
      </div>
    </form>
  );
}
