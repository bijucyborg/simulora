import { useRef, useState } from "react";
import { address } from "./api";

export const FILE_ACCEPT = ".xlsx,.xlsm,.csv,.tsv,.txt,.pdf,.docx,.md";

/** Sends one Excel or CSV file to the service. The AI model never gets the file itself. */
export async function uploadFile(file: File): Promise<string> {
  try {
    const r = await fetch(`${address("~/files")}?name=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    });
    const said = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof said.detail === "string" ? said.detail : "The file could not be uploaded.");
    return said.name as string;
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error("The service cannot be reached. Check that it is running.");
    }
    throw error;
  }
}

/** Button wrapper for uploading a single Excel or CSV file. */
export function UploadFile({ onDone, primary = false }: { onDone: (name: string) => void; primary?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function take(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setProblem("");
    try {
      onDone(await uploadFile(file));
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  return (
    <>
      <input ref={input} type="file" hidden accept={FILE_ACCEPT} aria-label="File" onChange={(e) => take(e.target.files?.[0])} />
      <button type="button" className={primary ? "primary" : undefined} disabled={busy} onClick={() => input.current?.click()}>
        {busy ? "Uploading" : "Upload a file"}</button>
      {problem && <p className="alert" role="alert">{problem}</p>}
    </>
  );
}
