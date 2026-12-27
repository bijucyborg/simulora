import { useEffect, useState } from "react";
import { get } from "./api";
import type { Comparison, Scenario } from "./types";

export function Compare({ scenarios, selected }: { scenarios: Scenario[]; selected: Scenario }) {
  const other = scenarios.find((s) => s.id === selected.parent_id) ?? scenarios.find((s) => s.id !== selected.id)!;
  const isBase = scenarios.some((s) => s.parent_id === selected.id) && !selected.parent_id;
  const [first, setFirst] = useState(isBase ? selected.id : other.id);
  const [second, setSecond] = useState(isBase ? scenarios.at(-1)!.id : selected.id);
  const [found, setFound] = useState<Comparison | null>(null);
  const [problem, setProblem] = useState("");
  const ready = [first, second].map((id) => scenarios.find((s) => s.id === id)?.run?.status).join();
  useEffect(() => {
    let current = true;
    setFound(null);
    setProblem("");
    get<Comparison>(`/api/compare?first=${first}&second=${second}`)
      .then((c) => current && setFound(c)).catch((e: Error) => current && setProblem(e.message));
    return () => { current = false; };
  }, [first, second, ready]);
  const pick = (label: string, value: string, set: (id: string) => void) => (
    <label>{label}<select value={value} onChange={(e) => set(e.target.value)}>
      {scenarios.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
  );
  return (
    <>
      <div className="picks">{pick("Compare", first, setFirst)}{pick("with", second, setSecond)}</div>
      {problem && <p className="note">{problem}</p>}
      {!found && !problem && <div className="skeleton tall" role="status" aria-label="Comparing" />}
      {found && (
        <>
          {found.caution && <p className="note">{found.caution}</p>}
          <div className="scroll" tabIndex={0} role="region" aria-label="Comparison">
            <table className="compare">
              <thead><tr><th scope="col">Figure</th><th scope="col">{found.first}</th><th scope="col">{found.second}</th><th scope="col">Difference</th></tr></thead>
              <tbody>{found.figures.map((r) => (
                <tr key={r.figure} data-same={r.first === r.second}><th scope="row">{r.figure}</th><td>{r.first}</td><td>{r.second}</td>
                  <td>{r.first === r.second ? "Same" : r.difference
                    ? <>{r.difference}{r.difference_percent && <small>{r.difference_percent}</small>}</> : "Different"}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
