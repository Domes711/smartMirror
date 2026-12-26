// Live messages from the broker, as the gateway passes them on.
import { useEffect, useRef, useState } from "react";
import type { LogEntry } from "../api";

export function Messages({ log }: { log: LogEntry[] }) {
  const [filter, setFilter] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const shown = log.filter((m) => m.topic.includes(filter));

  // Follow new messages, unless somebody scrolled up to read.
  useEffect(() => {
    if (atEnd.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [shown.length, log]);

  return (
    <section className="messages">
      <header>
        <h2>Zprávy</h2>
        <input value={filter} placeholder="filtr, např. display" aria-label="Filtr zpráv"
          onChange={(e) => setFilter(e.target.value)} />
      </header>
      <div className="log" ref={box} onScroll={(e) => {
        const { scrollTop, scrollHeight, clientHeight } = e.currentTarget;
        atEnd.current = scrollHeight - scrollTop - clientHeight < 20;
      }}>
        {shown.length === 0 && <p>Zatím nic nepřišlo.</p>}
        {shown.map((m) => (
          <div key={m.id}>
            <time>{m.time}</time>
            <b>{m.topic.replace("smartmirror/", "")}</b>
            <span>{JSON.stringify(m.payload)}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
