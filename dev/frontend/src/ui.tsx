// Small pieces shared by the panels.
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { send, type Payload, type Profile } from "./api";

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

/** Sends the value when it is released, not on every move. */
export function Slider({ label, value, onDone }: {
  label: string;
  /** Undefined when it is not known. */
  value: number | undefined;
  onDone: (value: number) => void;
}) {
  const [shown, setShown] = useState(value ?? 0);
  useEffect(() => setShown(value ?? 0), [value]);
  const done = () => value !== undefined && shown !== value && onDone(shown);
  return (
    <label className="slider">
      <span>{label}</span>
      <input type="range" min={0} max={100} value={shown} disabled={value === undefined}
        onChange={(e) => setShown(Number(e.target.value))}
        onPointerUp={done} onKeyUp={done} onBlur={done} />
      <output>{value === undefined ? "?" : shown}</output>
    </label>
  );
}

export function ProfileSelect({ profiles, value, onChange }: {
  profiles: Profile[];
  value: number;
  onChange: (profileId: number) => void;
}) {
  return (
    <select value={value} aria-label="Profil" onChange={(e) => onChange(Number(e.target.value))}>
      {profiles.map((p) => <option key={p.profileId} value={p.profileId}>{p.name}</option>)}
    </select>
  );
}

/** The chosen profile, or the first one when the chosen one was deleted. */
export function useProfile(profiles: Profile[]) {
  const [chosen, choose] = useState(0);
  const exists = profiles.some((p) => p.profileId === chosen);
  return [exists ? chosen : profiles[0]?.profileId ?? 0, choose] as const;
}

/** Asks for something and asks again when `reload` changes. Null while there
 * is no answer. */
export function useQuery(feature: string, command: string, payload: Payload | null, reload: unknown) {
  const [data, setData] = useState<Payload | null>(null);
  const key = JSON.stringify(payload);
  useEffect(() => {
    let current = true;      // an older answer must not replace a newer one
    if (key === "null") setData(null);
    else send(feature, command, JSON.parse(key)).then((r) => current && setData(r.ok ? r.data : null));
    return () => { current = false; };
  }, [feature, command, key, reload]);
  return data;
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
