// Everything the page knows about the gateway: the live data and commands.
import { useEffect, useState } from "react";

export type Payload = Record<string, unknown>;
export type Topics = Record<string, Payload>;

export interface LogEntry {
  id: number;
  time: string;
  topic: string;
  payload: Payload;
}

export interface Live {
  /** Whether the gateway answers. */
  connected: boolean;
  /** The last value of every topic that has one. */
  topics: Topics;
  /** How many times data said that something changed, for loading it again. */
  changes: Record<string, number>;
  log: LogEntry[];
}

export interface Profile {
  profileId: number;
  name: string;
  isDefault: boolean;
  createdAt: string;
}

/** Some errors say more, for example who uses a module. */
export type Result = { ok: true; data: Payload } | { ok: false; error: string; profileIds?: unknown };

const MAX_LOG = 300;
const RETRY_MS = 1500;
// A stream has the last value too, but it is too fast for the log.
const REMEMBERED = ["online", "config", "state", "stream"];

const CHANGED = "smartmirror/data/event/changed";

const kindOf = (topic: string) => topic.split("/")[2];

export const isOnline = (topics: Topics, feature: string) =>
  topics[`smartmirror/${feature}/online`]?.online === true;

export const profilesOf = (topics: Topics) =>
  (topics["smartmirror/data/state/profiles"]?.profiles ?? []) as Profile[];

export function useLive(): Live {
  const [live, setLive] = useState<Live>({ connected: false, topics: {}, changes: {}, log: [] });

  useEffect(() => {
    let source: EventSource;
    let retry: number | undefined;
    let nextId = 0;

    const open = () => {
      source = new EventSource("/api/live");
      source.addEventListener("snapshot", (event) => {
        const topics: Topics = JSON.parse(event.data);
        setLive((l) => ({ ...l, connected: true, topics }));
      });
      source.addEventListener("message", (event) => {
        const { topic, payload } = JSON.parse(event.data);
        const entry = { id: nextId++, time: new Date().toLocaleTimeString("cs"), topic, payload };
        setLive((l) => ({
          connected: true,
          topics: REMEMBERED.includes(kindOf(topic)) ? { ...l.topics, [topic]: payload } : l.topics,
          changes: topic === CHANGED
            ? { ...l.changes, [payload.what]: (l.changes[payload.what] ?? 0) + 1 } : l.changes,
          log: kindOf(topic) === "stream" ? l.log : [...l.log, entry].slice(-MAX_LOG),
        }));
      });
      // The browser gives up when the gateway does not run, so try again here.
      source.onerror = () => {
        source.close();
        setLive((l) => ({ ...l, connected: false, topics: {} }));
        retry = window.setTimeout(open, RETRY_MS);
      };
    };

    open();
    return () => {
      window.clearTimeout(retry);
      source.close();
    };
  }, []);

  return live;
}

export async function send(feature: string, command: string, payload: Payload): Promise<Result> {
  try {
    const response = await fetch(`/api/${feature}/${command}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    return response.ok ? { ok: true, data } : { ok: false, ...data };
  } catch {
    return { ok: false, error: "gateway neodpovídá" };
  }
}
