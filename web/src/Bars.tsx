import { percent } from "./units";

/** Shares of 100% as a labelled list. The number is always written out. */
export function Bars({ title, rows }: { title: string; rows: { label: string; share: number }[] }) {
  return (
    <section>
      <h3>{title}</h3>
      <ul className="bars">
        {rows.map((r) => (
          <li key={r.label}>
            <span>{r.label}</span>
            <span className="track" aria-hidden="true"><span style={{ width: percent(Math.min(1, r.share)) }} /></span>
            <span className="number">{percent(r.share)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
