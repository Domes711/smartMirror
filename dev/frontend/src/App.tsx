// A page for trying out what is finished. Every step of docs/v1/plan.md that
// has something to try adds a panel here.
import { useLive } from "./api";
import { Audio } from "./panels/Audio";
import { Catalog } from "./panels/Catalog";
import { Display } from "./panels/Display";
import { Features } from "./panels/Features";
import { Messages } from "./panels/Messages";
import { People } from "./panels/People";
import { Profiles } from "./panels/Profiles";
import { Sensors } from "./panels/Sensors";
import { Settings } from "./panels/Settings";

export default function App() {
  const { connected, topics, changes, log } = useLive();
  return (
    <main>
      <header className="top">
        <h1>Smart Mirror: dev</h1>
        <span className={connected ? "dot on" : "dot off"} />
        <span className="note">
          {connected ? "gateway připojená" : "gateway neběží, spusť dev/v1.sh"}
        </span>
      </header>
      <div className="columns">
        <div className="panels">
          <Features topics={topics} />
          <Sensors topics={topics} />
          <Display topics={topics} />
          <Audio topics={topics} />
          <Profiles topics={topics} />
          <Settings topics={topics} />
          <People topics={topics} changes={changes} />
          <Catalog topics={topics} changes={changes} />
        </div>
        <Messages log={log} />
      </div>
    </main>
  );
}
