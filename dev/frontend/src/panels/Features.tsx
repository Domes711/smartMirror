// Which features run and what they say about themselves.
import { isOnline, type Topics } from "../api";
import { Card } from "../ui";

const FEATURES = [
  "data", "presence", "radar", "distance", "display", "camera",
  "mic", "speaker", "core", "scenes", "modules", "ai_modules",
];

export function Features({ topics }: { topics: Topics }) {
  const runs = (name: string) => isOnline(topics, name);
  return (
    <Card title="Features" note={`běží ${FEATURES.filter(runs).length} z ${FEATURES.length}`}>
      <ul className="features">
        {FEATURES.map((name) => {
          const state = topics[`smartmirror/${name}/state`];
          return (
            <li key={name}>
              <span className={runs(name) ? "dot on" : "dot"} />
              <strong>{name}</strong>
              <code>{runs(name) && state ? JSON.stringify(state) : ""}</code>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
