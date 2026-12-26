// People the mirror knows. Deleting comes in step 10, it needs the camera.
import { useState, type FormEvent } from "react";
import type { Topics } from "../api";
import { Card, useCommand } from "../ui";

interface Profile {
  profileId: number;
  name: string;
  isDefault: boolean;
  createdAt: string;
}

export function Profiles({ topics }: { topics: Topics }) {
  const [name, setName] = useState("");
  const { run, error } = useCommand();
  const profiles = (topics["smartmirror/data/state/profiles"]?.profiles ?? []) as Profile[];

  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (await run("data", "profile-create", { name })) setName("");
  };
  const rename = (profile: Profile) => {
    const changed = window.prompt("Nové jméno", profile.name);
    if (changed !== null) run("data", "profile-update", { profileId: profile.profileId, name: changed });
  };

  return (
    <Card title="Profily" online={topics["smartmirror/data/online"]?.online === true}>
      <ul className="profiles">
        {profiles.map((p) => (
          <li key={p.profileId}>
            <code>{p.profileId}</code>
            <strong>{p.name}</strong>
            <span className="note">{p.isDefault ? "výchozí" : new Date(p.createdAt).toLocaleString("cs")}</span>
            <button type="button" onClick={() => rename(p)}>Přejmenovat</button>
          </li>
        ))}
      </ul>
      <form className="row" onSubmit={create}>
        <input value={name} placeholder="Jméno" aria-label="Jméno nového profilu"
          onChange={(e) => setName(e.target.value)} />
        <button type="submit">Přidat</button>
      </form>
      {error}
    </Card>
  );
}
