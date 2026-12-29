// Messages for people. One waits until its person really sees it, its time runs
// from then.
import { useState, type FormEvent } from "react";
import { profilesOf, type Live } from "../api";
import { Card, ProfileSelect, useCommand, useProfile, useQuery } from "../ui";

interface Message {
  messageId: number;
  text: string;
  durationS: number;
  firstShownAt: string | null;
}

/** When it was seen and until when it is on the mirror. */
function progress({ durationS, firstShownAt }: Message) {
  if (!firstShownAt) return `${durationS} s, čeká`;
  const seen = new Date(firstShownAt);
  const end = new Date(seen.getTime() + durationS * 1000);
  return `${durationS} s, viděl ${seen.toLocaleString("cs")}, končí ${end.toLocaleTimeString("cs")}`;
}

export function People({ topics, changes }: Pick<Live, "topics" | "changes">) {
  const [text, setText] = useState("");
  const [seconds, setSeconds] = useState(60);
  const { run, error } = useCommand();
  const profiles = profilesOf(topics);
  const [profileId, setProfileId] = useProfile(profiles);
  const list = useQuery("data", "message-list", profiles.length ? { profileId } : null, changes.messages);
  const messages = (list?.messages ?? []) as Message[];

  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (await run("data", "message-add", { profileId, text, durationS: seconds })) setText("");
  };

  return (
    <Card title="Vzkazy" note={`čeká ${messages.filter((m) => !m.firstShownAt).length} z ${messages.length}`}>
      <form className="row" onSubmit={add}>
        <ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} />
        <input className="grow" value={text} placeholder="Vzkaz" aria-label="Text vzkazu"
          onChange={(e) => setText(e.target.value)} />
        <input className="short" type="number" min={1} value={seconds} aria-label="Kolik sekund"
          onChange={(e) => setSeconds(Number(e.target.value))} />
        <button type="submit">Poslat</button>
      </form>
      <ul className="sent">
        {messages.map((m) => (
          <li key={m.messageId}>
            <strong>{m.text}</strong>
            <span className="note">
              {progress(m)}
            </span>
            <button type="button" onClick={() => run("data", "message-delete", { messageId: m.messageId })}>
              Smazat
            </button>
          </li>
        ))}
      </ul>
      {error}
    </Card>
  );
}
