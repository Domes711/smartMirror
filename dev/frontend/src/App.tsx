// A page for trying out what is finished. Every step of docs/v1/plan.md that
// has something to try adds a panel here.
import { useLive } from "./api";
import { Display } from "./panels/Display";
import { Features } from "./panels/Features";
import { Messages } from "./panels/Messages";
import { Profiles } from "./panels/Profiles";
import { Settings } from "./panels/Settings";

export default function App() {
  const { connected, topics, log } = useLive();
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
          <Display topics={topics} />
          <Profiles topics={topics} />
          <Settings topics={topics} />
        </div>
        <Messages log={log} />
      </div>
    </main>
  );
}
