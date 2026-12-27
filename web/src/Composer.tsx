import { type KeyboardEvent, useState } from "react";

export function Composer({ busy = false, disabled = false, label, placeholder, onAsk, onStop }: {
  busy?: boolean; disabled?: boolean; label: string; placeholder: string; onAsk: (text: string) => void; onStop?: () => void;
}) {
  const [text, setText] = useState("");
  const submit = () => {
    if (!text.trim() || busy || disabled) return;
    onAsk(text.trim());
    setText("");
  };
  const key = (e: KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };
  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <textarea aria-label={label} placeholder={placeholder} rows={3} value={text} disabled={disabled}
        onChange={(e) => setText(e.target.value)} onKeyDown={key} maxLength={20000} />
      {busy ? <button type="button" onClick={onStop}>Stop</button>
        : <button className="primary" disabled={disabled || !text.trim()}>Send</button>}
    </form>
  );
}
