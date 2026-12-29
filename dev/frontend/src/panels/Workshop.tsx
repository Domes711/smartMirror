// The AI workshop: a conversation with the agent, the preview of the module
// and installing it.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { isOnline, send, type Live, type LogEntry } from "../api";
import { useInstalled } from "../scenes";
import { Card, useCommand, useQuery } from "../ui";

interface Session {
  sessionId: number;
  name: string;
  description: string;
  status: string;
}

interface Said {
  role: string;
  text: string;
}

const ERRORS: Record<string, string> = {
  nameTaken: "Tenhle název už má jiný modul.", invalidInput: "Tohle nejde použít.",
  moduleNotInstalled: "Modul není nainstalovaný.",
};

/** What the agent is saying right now, until its answer is saved. */
function useAnswer(sessionId: number, onEvent: Live["onEvent"]) {
  const [texts, setTexts] = useState<string[]>([]);
  const [working, setWorking] = useState("");
  const [failed, setFailed] = useState(false);
  const [finished, setFinished] = useState(0);

  useEffect(() => {
    setTexts([]);
    setWorking("");
    setFailed(false);
    return onEvent((entry: Pick<LogEntry, "topic" | "payload">) => {
      if (entry.topic !== `smartmirror/ai_modules/stream/${sessionId}`) return;
      const { type, text, tool, file } = entry.payload as Record<string, string>;
      switch (type) {
        case "text":
          setTexts((t) => [...t, text]);
          break;
        case "tool":
          setWorking([tool, file].filter(Boolean).join(" "));
          break;
        default:      // done or error
          setWorking("");
          setFailed(type === "error");
          setFinished((n) => n + 1);
      }
    });
  }, [sessionId, onEvent]);

  const begin = () => { setTexts([]); setFailed(false); setWorking("přemýšlí"); };
  return { texts, working, failed, finished, begin };
}

function Conversation({ session, onEvent, onClosed }: {
  session: Session;
  onEvent: Live["onEvent"];
  onClosed: () => void;
}) {
  const { sessionId, name } = session;
  const { run, error } = useCommand();
  const answer = useAnswer(sessionId, onEvent);
  const saved = useQuery("data", "ai-session-get", { sessionId }, answer.finished);
  const messages = ((saved?.session as { messages?: Said[] } | undefined)?.messages ?? []);
  const [text, setText] = useState("");
  const [asked, setAsked] = useState("");
  const [installing, setInstalling] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  // The saved conversation has it now.
  useEffect(() => setAsked(""), [saved]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [messages.length, answer.texts, asked]);

  const ask = async (event: FormEvent) => {
    event.preventDefault();
    answer.begin();
    if (await run("ai_modules", "message", { sessionId, message: text })) {
      setAsked(text);
      setText("");
    }
  };
  const install = async () => {
    setInstalling(true);
    const done = await run("ai_modules", "install", { sessionId });
    setInstalling(false);
    if (done) onClosed();
  };
  const discard = async () => {
    if (await run("ai_modules", "draft-delete", { sessionId })) onClosed();
  };

  return (
    <div className="workshop">
      <iframe key={answer.finished} title={`Náhled ${name}`} src={`/api/ai/${sessionId}/files/demo.html`} />
      <div className="chat">
        {messages.map((m, i) => <p key={i} className={m.role}>{m.text}</p>)}
        {asked && <p className="user">{asked}</p>}
        {asked && answer.texts.map((t, i) => <p key={i} className="assistant">{t}</p>)}
        {answer.working && <p className="note" role="status">Agent: {answer.working}…</p>}
        {answer.failed && <p className="error" role="alert">Agent skončil chybou, podrobnosti jsou v logu ai_modules.</p>}
        <div ref={end} />
      </div>
      <form className="row" onSubmit={ask}>
        <input className="grow" value={text} aria-label="Zpráva pro agenta" placeholder="Co má modul umět nebo změnit"
          onChange={(e) => setText(e.target.value)} />
        <button type="submit" disabled={!text.trim() || !!answer.working}>Poslat</button>
      </form>
      <div className="row">
        <button type="button" disabled={installing || !!answer.working} onClick={install}>
          {installing ? "Instaluje se…" : "Nainstalovat na zrcadlo"}
        </button>
        <button type="button" disabled={installing} onClick={discard}>Zahodit</button>
      </div>
      {error}
    </div>
  );
}

export function Workshop({ topics, changes, onEvent }: Pick<Live, "topics" | "changes" | "onEvent">) {
  const online = isOnline(topics, "ai_modules");
  const state = topics["smartmirror/ai_modules/state"];
  const list = useQuery("data", "ai-session-list", isOnline(topics, "data") ? {} : null, changes.ai);
  const sessions = ((list?.sessions ?? []) as Session[]).filter((s) => s.status === "draft");
  const installed = useInstalled(`${changes.catalog} ${isOnline(topics, "data")}`);
  const [open, setOpen] = useState(0);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [edited, setEdited] = useState(0);
  const [problem, setProblem] = useState("");
  const session = sessions.find((s) => s.sessionId === open);

  const begin = async (command: string, payload: Record<string, unknown>) => {
    const result = await send("ai_modules", command, payload);
    setProblem(result.ok ? "" : ERRORS[result.error] ?? `${command}: ${result.error}`);
    if (!result.ok) return;
    setOpen(Number(result.data.sessionId));
    setName("");
    setDescription("");
  };

  return (
    <Card title="AI dílna" online={online}
      note={!state ? undefined : state.claudeCli ? String(state.model) : "chybí claude CLI"}>
      <form className="row wrap" onSubmit={(e) => { e.preventDefault(); begin("draft-create", { name, description }); }}>
        <input value={name} aria-label="Název nového modulu" placeholder="Název nového modulu"
          onChange={(e) => setName(e.target.value)} />
        <input className="grow" value={description} aria-label="Co má dělat" placeholder="Co má dělat"
          onChange={(e) => setDescription(e.target.value)} />
        <button type="submit" disabled={!online || !name.trim()}>Vytvořit</button>
      </form>
      <div className="row">
        <select value={edited || installed[0]?.moduleId || 0} aria-label="Modul k úpravě"
          onChange={(e) => setEdited(Number(e.target.value))}>
          {installed.map((m) => <option key={m.moduleId} value={m.moduleId}>{m.label}</option>)}
        </select>
        <button type="button" disabled={!online || installed.length === 0}
          onClick={() => begin("edit-open", { moduleId: edited || installed[0].moduleId })}>Upravit</button>
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      {sessions.length > 0 && (
        <div className="row wrap">
          <span className="note">Rozpracované:</span>
          {sessions.map((s) => (
            <button type="button" key={s.sessionId} aria-pressed={s.sessionId === open}
              className={s.sessionId === open ? "chosen" : ""}
              onClick={() => setOpen(s.sessionId === open ? 0 : s.sessionId)}>{s.name}</button>
          ))}
        </div>
      )}
      {session && (
        <Conversation key={session.sessionId} session={session} onEvent={onEvent} onClosed={() => setOpen(0)} />
      )}
    </Card>
  );
}
