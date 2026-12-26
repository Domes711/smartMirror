// Messages for people. One waits until its person really sees it.
import { useState, type FormEvent } from "react";
import { profilesOf, type Live } from "../api";
import { Card, ProfileSelect, useCommand, useProfile, useQuery } from "../ui";

interface Message {
  messageId: number;
  text: string;
  durationS: number;
  firstShownAt: string | null;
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
    <Card title="Vzkazy" note="čekají, až je člověk uvidí">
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
              {m.durationS} s, {m.firstShownAt
                ? `viděl ${new Date(m.firstShownAt).toLocaleTimeString("cs")}` : "čeká"}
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
