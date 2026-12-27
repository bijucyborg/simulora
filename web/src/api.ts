export class ApiError extends Error {}

function explain(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail.map((d) => (typeof d === "string" ? d : String((d as { msg?: string }).msg ?? ""))
      .replace(/^Value error, /, "")).join(" ");
  return "Something went wrong. Please try again.";
}

async function check(response: Response): Promise<Response> {
  if (response.ok) return response;
  if (response.status === 401 && !response.url.endsWith("/api/sign-in")) dispatchEvent(new Event("signed-out"));
  const body = await response.json().catch(() => ({}));
  throw new ApiError(explain(body.detail));
}

let workspace = "";
export const enter = (id: string) => { workspace = id; };
/** An address that starts with ~ is inside the current workspace. */
export const address = (path: string) => path.replace(/^~/, `/api/workspaces/${workspace}`);

async function reach(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(address(path), init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("The service cannot be reached. Check that it is running.");
  }
}

export async function get<T>(path: string): Promise<T> {
  return (await check(await reach(path))).json();
}

export async function send<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  const response = await check(await reach(path, {
    method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
  }));
  return response.status === 204 ? undefined as T : response.json();
}

export async function remove(path: string): Promise<void> {
  await check(await reach(path, { method: "DELETE" }));
}

export const timeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** Sends a chat message. Calls `onStep` while the assistant works; ends with the answer or throws. */
export async function chat(conversation: string, text: string, onStep: (step: string) => void, signal: AbortSignal) {
  const response = await check(await reach(`~/conversations/${conversation}/messages`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, time_zone: timeZone() }), signal,
  }));
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) throw new ApiError("The connection was lost before the answer arrived.");
    rest += value;
    const events = rest.split("\n\n");
    rest = events.pop()!;
    for (const event of events) {
      const name = /^event: (.*)$/m.exec(event)?.[1];
      const data = /^data: (.*)$/m.exec(event)?.[1];
      if (!name || !data) continue;
      const { text: message } = JSON.parse(data);
      if (name === "progress") onStep(message);
      if (name === "error") throw new ApiError(message);
      if (name === "answer") return;
    }
  }
}
