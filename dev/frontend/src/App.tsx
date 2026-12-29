// A page for trying out what is finished. Every step of docs/v1/plan.md that
// has something to try adds a panel here.
import { isOnline, useLive } from "./api";
import { Audio } from "./panels/Audio";
import { Camera } from "./panels/Camera";
import { Catalog } from "./panels/Catalog";
import { Display } from "./panels/Display";
import { Features } from "./panels/Features";
import { Messages } from "./panels/Messages";
import { Mirror } from "./panels/Mirror";
import { People } from "./panels/People";
import { Photos } from "./panels/Photos";
import { Placement } from "./panels/Placement";
import { Profiles } from "./panels/Profiles";
import { Sensors } from "./panels/Sensors";
import { Settings } from "./panels/Settings";
import { Workshop } from "./panels/Workshop";

// What the panels below need. The page updates itself, features do not.
const NEEDED = ["data", "radar", "distance", "presence", "display", "camera", "mic", "speaker", "scenes", "modules", "ai_modules", "core"];

export default function App() {
  const { connected, topics, changes, log, onEvent } = useLive();
  const missing = NEEDED.filter((name) => !isOnline(topics, name));
  return (
    <main>
      <header className="top">
        <h1>Smart Mirror: dev</h1>
        <span className={connected ? "dot on" : "dot off"} />
        <span className="note">
          {connected ? "gateway připojená" : "gateway neběží, spusť dev/v1.sh"}
        </span>
      </header>
      {connected && missing.length > 0 && (
        <p className="warning" role="status">
          Neběží: {missing.join(", ")}. Ukonči dev/v1.sh pomocí Ctrl+C a spusť ho znovu.
        </p>
      )}
      <div className="columns">
        <div className="panels">
          <Features topics={topics} />
          <Mirror topics={topics} />
          <Placement topics={topics} changes={changes} />
          <Sensors topics={topics} />
          <Camera topics={topics} log={log} />
          <Display topics={topics} />
          <Audio topics={topics} />
          <Profiles topics={topics} />
          <Photos topics={topics} />
          <Settings topics={topics} />
          <People topics={topics} changes={changes} />
          <Catalog topics={topics} changes={changes} />
          <Workshop topics={topics} changes={changes} onEvent={onEvent} />
        </div>
        <Messages log={log} />
      </div>
    </main>
  );
}
