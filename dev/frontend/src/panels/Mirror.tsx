// The mirror itself: whom it shows, waking it up and the page it draws.
import { useState } from "react";
import { isOnline, profilesOf, type Topics } from "../api";
import { Card, Toggle, useCommand } from "../ui";

const MODES: Record<string, string> = {
  asleep: "spí", scanning: "poznává", user: "ukazuje", dimming: "stmívá se",
};

export function Mirror({ topics }: { topics: Topics }) {
  const [open, setOpen] = useState(true);
  const { run, error } = useCommand();
  const online = isOnline(topics, "core");
  const state = topics["smartmirror/core/state"] ?? {};
  const name = profilesOf(topics).find((p) => p.profileId === state.profileId)?.name;
  const address = `http://${window.location.hostname}:8080`;

  // The monitor and the picture are two features, the app switches both.
  const setActive = async (active: boolean) => {
    await run("display", "active", { active });
    await run("core", "active", { active });
  };

  return (
    <Card title="Zrcadlo" online={online}
      note={online ? [MODES[String(state.mode)], name].filter(Boolean).join(": ") : "neběží"}>
      <div className="row wrap">
        <button type="button" disabled={!online} onClick={() => setActive(true)}>Probudit</button>
        <button type="button" disabled={!online} onClick={() => setActive(false)}>Uspat</button>
        <Toggle on={open} onChange={setOpen} label="Ukázat zrcadlo" />
        <span>náhled</span>
        <a className="note" href={address} target="_blank" rel="noreferrer">otevřít samostatně</a>
      </div>
      {open && online && <iframe className="mirror" src={address} title="Zrcadlo" />}
      {error}
    </Card>
  );
}
