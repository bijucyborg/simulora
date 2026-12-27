import { type FormEvent, useEffect, useState } from "react";
import { send } from "./api";
import type { ModelChoice, ModelState } from "./types";

type Extra = "endpoint" | "region" | "project";
const PROVIDERS: { id: string; name: string; example: string; key: "needed" | "optional"; extra: Extra[]; help?: string }[] = [
  { id: "google", name: "Google Gemini", example: "gemini-3.8-flash", key: "needed", extra: [] },
  { id: "anthropic", name: "Anthropic Claude", example: "claude-opus-5-6", key: "needed", extra: [] },
  { id: "openai", name: "OpenAI", example: "", key: "needed", extra: [] },
  { id: "bedrock", name: "Amazon Bedrock", example: "", key: "optional", extra: ["region"], help: "Without a key, the AWS identity of this server is used." },
  { id: "vertex", name: "Google Cloud Vertex AI", example: "", key: "optional", extra: ["project", "region"], help: "Uses the Google Cloud identity of this server. A key is not used." },
  { id: "foundry", name: "Microsoft Foundry", example: "", key: "optional", extra: ["endpoint"], help: "Without a key, the Azure identity of this server is used. The model is your deployment name." },
  { id: "compatible", name: "Own server (Ollama, vLLM and others)", example: "", key: "optional", extra: ["endpoint"], help: "Any server that speaks the OpenAI protocol, for models that stay in your network." },
];
const LABEL: Record<Extra, [string, string]> = {
  endpoint: ["Address", "https://"], region: ["Region", "eu-central-1"], project: ["Project", ""],
};

export function Settings({ model, onSaved }: { model: ModelState | null; onSaved: () => Promise<void> }) {
  const [choice, setChoice] = useState<ModelChoice>({ provider: "google", model: "gemini-3.8-flash" });
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<"" | "test" | "save">("");
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (model?.choice) setChoice(model.choice); }, [model]);
  const p = PROVIDERS.find((x) => x.id === choice.provider)!;
  const stored = !!model?.has_key && model.choice?.provider === choice.provider && model.choice?.endpoint === choice.endpoint;

  async function act(kind: "test" | "save") {
    const extra = Object.fromEntries(p.extra.map((x) => [x, choice[x]?.trim()]).filter(([, v]) => v));
    const body = { choice: { provider: choice.provider, model: choice.model.trim(), ...extra }, key: key || undefined };
    setBusy(kind);
    setSaid(null);
    try {
      if (kind === "test") {
        const r = await send<{ ok: boolean; message: string }>("/api/model/test", body);
        setSaid({ ok: r.ok, text: r.message });
      } else {
        await send("/api/model", body, "PUT");
        setKey("");
        await onSaved();
        setSaid({ ok: true, text: "Saved. The chat uses this model from now on." });
      }
    } catch (error) {
      setSaid({ ok: false, text: (error as Error).message });
    } finally {
      setBusy("");
    }
  }
  return (
    <section className="settings">
      <h1>AI model</h1>
      <p>The chat runs on your own AI model. It receives your messages and the parts of a plan needed to answer them, including names. The planning itself runs on this server.</p>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); act("save"); }}>
        <label>Provider<select value={choice.provider} onChange={(e) => {
          const next = PROVIDERS.find((x) => x.id === e.target.value)!;
          setChoice({ provider: next.id, model: next.example });
          setKey("");
          setSaid(null);
        }}>{PROVIDERS.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
        {p.help && <p className="quiet">{p.help}</p>}
        <label>Model<input required value={choice.model} spellCheck={false} onChange={(e) => setChoice({ ...choice, model: e.target.value })} /></label>
        {p.extra.map((x) => <label key={x}>{LABEL[x][0]}<input required spellCheck={false} placeholder={LABEL[x][1]} value={choice[x] ?? ""}
          onChange={(e) => setChoice({ ...choice, [x]: e.target.value })} /></label>)}
        {p.id !== "vertex" && <label>{p.key === "needed" ? "API key" : "API key, if you use one"}
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
            placeholder={stored ? "A key is already set. Leave empty to keep it" : ""} /></label>}
        <div className="actions">
          <button type="button" disabled={!!busy || !choice.model.trim()} onClick={() => act("test")}>{busy === "test" ? "Testing" : "Test connection"}</button>
          <button className="primary" disabled={!!busy}>{busy === "save" ? "Saving" : "Save"}</button>
        </div>
        <div aria-live="polite">{said && <p className={said.ok ? "good" : "alert"}>{said.text}</p>}</div>
      </form>
    </section>
  );
}
