import { type FormEvent, useCallback, useEffect, useState } from "react";
import { get, remove, send } from "./api";
import { useMe } from "./me";
import { madeAt } from "./units";

interface TokenRow {
  id: string;
  name: string;
  role: "viewer" | "planner";
  prefix: string;
  created_by: string;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
}

interface CreatedToken {
  id: string;
  name: string;
  role: "viewer" | "planner";
  prefix: string;
  token: string;
  expires_at: string | null;
}

const EXPIRY_CHOICES = [
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "365", label: "1 year" },
  { value: "never", label: "Does not expire" },
];

export function Tokens() {
  const me = useMe();
  const [tokens, setTokens] = useState<TokenRow[] | null>(null);
  const [name, setName] = useState("");
  const [role, setRole] = useState<"planner" | "viewer">("planner");
  const [expiry, setExpiry] = useState("90");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<CreatedToken | null>(null);
  const [copied, setCopied] = useState<"" | "key" | "mcp">("");
  const [revoking, setRevoking] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(async () => {
    try {
      setTokens(await get<TokenRow[]>("~/tokens"));
    } catch (error) {
      setProblem((error as Error).message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setProblem("");
    setCreated(null);
    setCopied("");
    try {
      const expires_in_days = expiry === "never" ? null : Number(expiry);
      const made = await send<CreatedToken>("~/tokens", { name: name.trim(), role, expires_in_days });
      setCreated(made);
      setName("");
      await load();
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: string) {
    setRevoking("");
    setProblem("");
    try {
      await remove(`~/tokens/${id}`);
      await load();
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  const copy = (value: string, which: "key" | "mcp") =>
    navigator.clipboard.writeText(value).then(() => setCopied(which)).catch(() => undefined);

  const mcpSnippet = created
    ? JSON.stringify(
        {
          mcpServers: {
            simulora: {
              command: "simulora-mcp",
              env: {
                SIMULORA_URL: location.origin,
                SIMULORA_WORKSPACE_ID: me.workspace.id,
                SIMULORA_API_KEY: created.token,
              },
            },
          },
        },
        null,
        2,
      )
    : "";

  return (
    <section className="settings">
      <h1>API keys &amp; MCP</h1>
      <p>
        Create scoped keys for the <strong>Simulora MCP server</strong>, Python SDK, or automated workflows.
        Keys work only inside <strong>{me.workspace.name}</strong> and never grant admin rights.
      </p>
      <p className="quiet">
        Workspace ID: <code>{me.workspace.id}</code>
      </p>
      {problem && <p className="alert" role="alert">{problem}</p>}

      {created && (
        <div className="note once" role="status">
          <p>
            <strong>Copy this key now</strong> — it is shown only once.
          </p>
          <input readOnly aria-label="API key" value={created.token} onFocus={(e) => e.target.select()} />
          <div className="actions">
            <button type="button" onClick={() => copy(created.token, "key")}>
              {copied === "key" ? "Copied key" : "Copy API key"}
            </button>
            <button type="button" onClick={() => copy(mcpSnippet, "mcp")}>
              {copied === "mcp" ? "Copied MCP config" : "Copy MCP JSON config"}
            </button>
          </div>
          <details className="raw">
            <summary>MCP client configuration snippet</summary>
            <pre>{mcpSnippet}</pre>
          </details>
        </div>
      )}

      <h2>Create a new key</h2>
      <form onSubmit={create}>
        <label>
          Name
          <input
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Claude Desktop MCP, Nightly CI"
          />
        </label>
        <fieldset className="roles">
          <legend>Access level</legend>
          <label>
            <input type="radio" name="role" value="planner" checked={role === "planner"} onChange={() => setRole("planner")} />
            <span>
              <strong>Planner</strong>
              <small>Run shifts &amp; 3D load plans, chat, upload files, verify and compare scenarios.</small>
            </span>
          </label>
          <label>
            <input type="radio" name="role" value="viewer" checked={role === "viewer"} onChange={() => setRole("viewer")} />
            <span>
              <strong>Viewer</strong>
              <small>Read-only: inspect plans, compare versions, run verification checks, download Excel.</small>
            </span>
          </label>
        </fieldset>
        <label>
          Expires in
          <select value={expiry} onChange={(e) => setExpiry(e.target.value)}>
            {EXPIRY_CHOICES.map((c) => (
              <option key={c.value} value={c.value}>{c.label}</option>
            ))}
          </select>
        </label>
        <div className="actions">
          <button className="primary" disabled={busy || !name.trim()}>
            {busy ? "Creating" : "Create API key"}
          </button>
        </div>
      </form>

      <h2>Active keys</h2>
      {tokens === null && !problem && <div className="skeleton" role="status" aria-label="Loading" />}
      {tokens?.length === 0 && <p className="quiet">No API keys created in this workspace yet.</p>}
      {!!tokens?.length && (
        <ul className="examples">
          {tokens.map((t) => (
            <li key={t.id}>
              <div>
                <h3>{t.name}</h3>
                <p className="quiet">
                  <code>{t.prefix}…</code> · {t.role === "planner" ? "Planner" : "Viewer"} · created {madeAt(t.created_at)}
                  {t.expires_at ? ` · expires ${madeAt(t.expires_at)}` : " · no expiry"}
                  {t.last_used_at ? ` · last used ${madeAt(t.last_used_at)}` : " · never used"}
                </p>
              </div>
              {revoking === t.id ? (
                <div className="actions">
                  <button type="button" onClick={() => revoke(t.id)}>Yes, revoke</button>
                  <button type="button" onClick={() => setRevoking("")}>Keep</button>
                </div>
              ) : (
                <button type="button" onClick={() => setRevoking(t.id)}>
                  Revoke<span className="hidden"> {t.name}</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
