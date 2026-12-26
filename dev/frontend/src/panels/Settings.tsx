// Settings of every device, for display and core of any person. Each value can
// be changed.
import { useEffect, useState } from "react";
import { profilesOf, type Payload, type Topics } from "../api";
import { Card, ProfileSelect, Toggle, useCommand, useProfile, useQuery } from "../ui";

const DEVICES = ["display", "core", "camera", "radar", "distance", "mic", "speaker"];
const PER_PROFILE = ["display", "core"];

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
  const [saved, setSaved] = useState(0);
  const { run, error } = useCommand();
  const profiles = profilesOf(topics);
  const [profileId, setProfileId] = useProfile(profiles);
  const personal = PER_PROFILE.includes(device);
  const owner = personal ? { profileId } : {};
  // Asked for again after a save here and when data sends new settings.
  const settings = topics[`smartmirror/${device}/config/set`];
  const answer = useQuery("data", "config-get", settings ? { device, ...owner } : null,
    `${saved} ${JSON.stringify(settings)}`);
  const values = (answer?.values ?? {}) as Payload;
  const change = async (command: string, payload: Payload) => {
    if (await run("data", command, { device, ...owner, ...payload })) setSaved((n) => n + 1);
  };

  return (
    <Card title="Nastavení" note={personal ? "každý má svoje" : "společné pro všechny"}>
      <div className="row">
        <select value={device} aria-label="Zařízení" onChange={(e) => setDevice(e.target.value)}>
          {DEVICES.map((name) => <option key={name}>{name}</option>)}
        </select>
        {personal && <ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} />}
        <button type="button" onClick={() => change("config-reset", {})}>
          Výchozí hodnoty
        </button>
      </div>
      <dl className="values">
        {Object.entries(values).map(([key, value]) => (
          <div key={`${device}.${personal && profileId}.${key}`}>
            <dt>{key}</dt>
            <dd>
              <Value name={key} value={value}
                onSave={(changed) => change("config-save", { values: { [key]: changed } })} />
            </dd>
          </div>
        ))}
      </dl>
      {error}
    </Card>
  );
}
