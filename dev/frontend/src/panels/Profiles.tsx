// People the mirror knows. Deleting works only while the camera runs, it has
// their photos.
import { useState, type FormEvent } from "react";
import { isOnline, profilesOf, type Profile, type Topics } from "../api";
import { Card, useCommand } from "../ui";

export function Profiles({ topics }: { topics: Topics }) {
  const [name, setName] = useState("");
  const { run, error } = useCommand();

  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (await run("data", "profile-create", { name })) setName("");
  };
  const rename = (profile: Profile) => {
    const changed = window.prompt("Nové jméno", profile.name);
    if (changed !== null) run("data", "profile-update", { profileId: profile.profileId, name: changed });
  };

  const remove = (profile: Profile) => {
    if (window.confirm(`Smazat profil ${profile.name} i s fotkami, scénami a vzkazy?`))
      run("data", "profile-delete", { profileId: profile.profileId });
  };

  return (
    <Card title="Profily" online={isOnline(topics, "data")}>
      <ul className="profiles">
        {profilesOf(topics).map((p) => (
          <li key={p.profileId}>
            <code>{p.profileId}</code>
            <strong>{p.name}</strong>
            <span className="note">{p.isDefault ? "výchozí" : new Date(p.createdAt).toLocaleString("cs")}</span>
            <button type="button" onClick={() => rename(p)}>Přejmenovat</button>
            <button type="button" onClick={() => remove(p)}>Smazat</button>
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
