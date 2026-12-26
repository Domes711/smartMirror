// Small pieces shared by the panels.
import { useCallback, useState, type ReactNode } from "react";
import { send, type Payload } from "./api";

export function Card({ title, note, online, children }: {
  title: string;
  note?: string;
  online?: boolean;
  children?: ReactNode;
}) {
  return (
    <section className="card">
      <header>
        {online !== undefined && <span className={online ? "dot on" : "dot"} />}
        <h2>{title}</h2>
        {note && <span className="note">{note}</span>}
      </header>
      {children}
    </section>
  );
}

export function Toggle({ on, onChange, label, disabled }: {
  on: boolean;
  onChange: (on: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      className={on ? "toggle on" : "toggle"}
      onClick={() => onChange(!on)}
    />
  );
}

/** Sends commands of one panel and remembers why the last one was refused. */
export function useCommand() {
  const [error, setError] = useState("");
  const run = useCallback(async (feature: string, command: string, payload: Payload) => {
    const result = await send(feature, command, payload);
    setError(result.ok ? "" : `${command}: ${result.error}`);
    return result.ok;
  }, []);
  return { run, error: error && <p className="error" role="alert">{error}</p> };
}
