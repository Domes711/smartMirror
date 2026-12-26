// Settings of every device as data sends them. Each value can be changed.
import { useEffect, useState } from "react";
import type { Payload, Topics } from "../api";
import { Card, Toggle, useCommand } from "../ui";

const DEVICES = ["display", "core", "camera", "radar", "distance", "mic", "speaker"];

/** Texts are written as they are, everything else as JSON. */
function Value({ name, value, onSave }: {
  name: string;
  value: unknown;
  onSave: (value: unknown) => void;
}) {
  const isText = typeof value === "string";
  const written = isText ? value : JSON.stringify(value);
  const [text, setText] = useState(written);
  const [wrong, setWrong] = useState(false);
  useEffect(() => { setText(written); setWrong(false); }, [written]);

  const save = () => {
    if (text === written) return;
    try {
      onSave(isText ? text : JSON.parse(text));
      setWrong(false);
    } catch {
      setWrong(true);
    }
  };
  if (typeof value === "boolean") return <Toggle on={value} label={name} onChange={onSave} />;
  return (
    <input value={text} aria-label={name} aria-invalid={wrong} onChange={(e) => setText(e.target.value)}
      onBlur={save} onKeyDown={(e) => e.key === "Enter" && save()} />
  );
}

export function Settings({ topics }: { topics: Topics }) {
  const [device, setDevice] = useState(DEVICES[0]);
  const { run, error } = useCommand();
  const { profileId, ...values }: Payload = topics[`smartmirror/${device}/config/set`] ?? {};
  // Only display and core have settings of a person.
  const owner = profileId === undefined ? {} : { profileId };

  return (
    <Card title="Nastavení" note={profileId === undefined ? "společné pro všechny" : `profil ${profileId}`}>
      <div className="row">
        <select value={device} aria-label="Zařízení" onChange={(e) => setDevice(e.target.value)}>
          {DEVICES.map((name) => <option key={name}>{name}</option>)}
        </select>
        <button type="button" onClick={() => run("data", "config-reset", { device, ...owner })}>
          Výchozí hodnoty
        </button>
      </div>
      <dl className="values">
        {Object.entries(values).map(([key, value]) => (
          <div key={`${device}.${key}`}>
            <dt>{key}</dt>
            <dd>
              <Value name={key} value={value} onSave={(changed) =>
                run("data", "config-save", { device, ...owner, values: { [key]: changed } })} />
            </dd>
          </div>
        ))}
      </dl>
      {error}
    </Card>
  );
}
