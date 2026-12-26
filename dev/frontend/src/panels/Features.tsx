// Which features run and what they say about themselves.
import type { Topics } from "../api";
import { Card } from "../ui";

const FEATURES = [
  "data", "presence", "radar", "distance", "display", "camera",
  "mic", "speaker", "core", "scenes", "modules", "ai_modules",
];

export function Features({ topics }: { topics: Topics }) {
  const isOnline = (name: string) => topics[`smartmirror/${name}/online`]?.online === true;
  return (
    <Card title="Features" note={`běží ${FEATURES.filter(isOnline).length} z ${FEATURES.length}`}>
      <ul className="features">
        {FEATURES.map((name) => {
          const state = topics[`smartmirror/${name}/state`];
          return (
            <li key={name}>
              <span className={isOnline(name) ? "dot on" : "dot"} />
              <strong>{name}</strong>
              <code>{isOnline(name) && state ? JSON.stringify(state) : ""}</code>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
