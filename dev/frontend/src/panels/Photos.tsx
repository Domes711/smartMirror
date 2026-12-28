// Photos of a person and learning the face from them.
import { useState, type FormEvent } from "react";
import { isOnline, profilesOf, send, type Topics } from "../api";
import { Card, ProfileSelect, useCommand, useProfile } from "../ui";

interface Photo {
  photoId: string;
  profileId: number;
  createdAt: string;
}

const TRAINING: Record<string, string> = {
  running: "Učí se…", done: "Naučeno.", noFace: "Na žádné fotce nenašla obličej.", failed: "Učení selhalo.",
};

/** The content of a file as base64, without the beginning of the data URL. */
const contentOf = (file: File) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});

export function Photos({ topics }: { topics: Topics }) {
  // The default profile is for people the camera does not know.
  const people = profilesOf(topics).filter((p) => !p.isDefault);
  const [profileId, setProfileId] = useProfile(people);
  const [newName, setNewName] = useState("");
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const { run, error } = useCommand();
  const online = isOnline(topics, "camera");
  const photos = ((topics["smartmirror/camera/state/photos"]?.photos ?? []) as Photo[])
    .filter((p) => p.profileId === profileId);
  const training = topics["smartmirror/camera/state/training"];

  const whileBusy = async (work: () => Promise<unknown>) => {
    setBusy(true);
    await work();
    setBusy(false);
  };
  const create = async (event: FormEvent) => {
    event.preventDefault();
    const result = await send("data", "profile-create", { name: newName });
    setRefused(result.ok ? "" : `profile-create: ${result.error}`);
    if (!result.ok) return;
    setProfileId(Number(result.data.profileId));
    setNewName("");
  };
  const upload = (files: FileList | null) => whileBusy(async () => {
    for (const file of Array.from(files ?? []))
      if (!await run("camera", "photo-put", { profileId, data: await contentOf(file) })) break;
  });

  const name = people.find((p) => p.profileId === profileId)?.name;
  const ready = online && name !== undefined && !busy;

  return (
    <Card title="Fotky a obličej" online={online} note={name && `${name}: ${photos.length} fotek`}>
      <div className="row wrap">
        <span>Čí je to obličej</span>
        {people.length > 0 && <ProfileSelect profiles={people} value={profileId} onChange={setProfileId} />}
        <form className="row" onSubmit={create}>
          <input value={newName} placeholder="nový člověk" aria-label="Jméno nového člověka"
            onChange={(e) => setNewName(e.target.value)} />
          <button type="submit" disabled={!newName.trim()}>Založit</button>
        </form>
      </div>
      {!name && <p className="note">Nejdřív založ člověka, kterému budou fotky patřit.</p>}
      <div className="row wrap">
        <button type="button" disabled={!ready}
          onClick={() => whileBusy(() => run("camera", "photo-capture", { profileId }))}>
          {busy ? "Pracuji…" : "Vyfotit kamerou"}
        </button>
        <input type="file" accept="image/*" multiple disabled={!ready} aria-label="Nahrát fotky"
          onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
      </div>
      <div className="photos">
        {photos.map((p) => (
          <figure key={p.photoId}>
            <img src={`/api/photos/${p.photoId}`} alt={`Fotka z ${new Date(p.createdAt).toLocaleString("cs")}`} />
            <button type="button" aria-label="Smazat fotku"
              onClick={() => run("camera", "photo-delete", { photoId: p.photoId })}>×</button>
          </figure>
        ))}
      </div>
      <div className="row wrap">
        <button type="button" disabled={!ready || photos.length === 0 || training?.status === "running"}
          onClick={() => run("camera", "train", { profileId })}>
          {name ? `Naučit obličej: ${name}` : "Naučit obličej"}
        </button>
        <span className="note">{training && TRAINING[String(training.error ?? training.status)]}</span>
      </div>
      {refused && <p className="error" role="alert">{refused}</p>}
      {error}
    </Card>
  );
}
