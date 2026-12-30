import { type DragEvent, type KeyboardEvent, useRef, useState } from "react";
import { FILE_ACCEPT, uploadFile } from "./Upload";

function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

export function Composer({
  busy = false,
  disabled = false,
  canUpload = false,
  label,
  placeholder,
  onAsk,
  onStop,
  onUploaded,
}: {
  busy?: boolean;
  disabled?: boolean;
  canUpload?: boolean;
  label: string;
  placeholder: string;
  onAsk: (text: string) => void;
  onStop?: () => void;
  onUploaded?: (name: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [attached, setAttached] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState("");

  const ready = !disabled && !busy && !uploading && (text.trim().length > 0 || attached.length > 0);

  async function take(list: FileList | null) {
    if (!list?.length || !canUpload || busy || disabled) return;
    setUploading(true);
    setProblem("");
    try {
      for (const file of Array.from(list)) {
        const name = await uploadFile(file);
        setAttached((all) => (all.includes(name) ? all : [...all, name]));
        onUploaded?.(name);
      }
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  }

  const submit = () => {
    if (!ready) return;
    const note = text.trim();
    const prefix = attached.length > 0 ? `I uploaded ${joinNames(attached)}.` : "";
    const message = prefix && note ? `${prefix}\n\n${note}` : prefix || note;
    onAsk(message);
    setText("");
    setAttached([]);
    setProblem("");
  };

  const key = (e: KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  const onDragOver = (e: DragEvent) => {
    if (!canUpload || disabled || busy) return;
    e.preventDefault();
    setDragging(true);
  };

  const onDrop = (e: DragEvent) => {
    if (!canUpload || disabled || busy) return;
    e.preventDefault();
    setDragging(false);
    take(e.dataTransfer.files);
  };

  return (
    <form
      className="composer"
      data-drag={dragging || undefined}
      onSubmit={(e) => { e.preventDefault(); submit(); }}
      onDragOver={onDragOver}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      {attached.length > 0 && (
        <ul className="attached" aria-label="Attached files">
          {attached.map((name) => (
            <li key={name}>
              <span>{name}</span>
              <button
                type="button"
                aria-label={`Remove ${name} from message`}
                onClick={() => setAttached((all) => all.filter((x) => x !== name))}
              >×</button>
            </li>
          ))}
        </ul>
      )}
      {problem && <p className="alert" role="alert">{problem}</p>}
      <textarea
        aria-label={label}
        placeholder={placeholder}
        rows={3}
        value={text}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={key}
        maxLength={20000}
      />
      <div className="composer-actions">
        {canUpload && (
          <>
            <input
              ref={input}
              type="file"
              hidden
              multiple
              accept={FILE_ACCEPT}
              aria-label="Upload Excel or CSV file"
              onChange={(e) => take(e.target.files)}
            />
            <button
              type="button"
              disabled={disabled || busy || uploading}
              onClick={() => input.current?.click()}
              title="Attach Excel or CSV files"
            >
              {uploading ? "Uploading" : "Attach file"}
            </button>
          </>
        )}
        {busy ? (
          <button type="button" onClick={onStop}>Stop</button>
        ) : (
          <button className="primary" disabled={!ready}>Send</button>
        )}
      </div>
    </form>
  );
}
