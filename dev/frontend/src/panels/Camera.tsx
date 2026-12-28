// The camera: the live picture, whom it sees and the gesture. Dev mode has to
// be repeated, the camera ends it by itself when the page is closed.
import { useEffect, useState } from "react";
import { isOnline, profilesOf, send, type LogEntry, type Topics } from "../api";
import { Card, Toggle, useCommand } from "../ui";

const RENEW_MS = 5000;      // it ends after 20 s

const MODES: Record<string, string> = {
  idle: "nic nehledá", face: "hledá obličej", gesture: "sleduje prsty", learn: "dev režim",
};

export function Camera({ topics, log }: { topics: Topics; log: LogEntry[] }) {
  const [devMode, setDevMode] = useState<"learn" | "gesture" | null>(null);
  const [stream, setStream] = useState(0);
  const { run, error } = useCommand();
  const online = isOnline(topics, "camera");
  const state = topics["smartmirror/camera/state"] ?? {};
  const nameOf = (id: unknown) =>
    id == null ? "nikoho známého" : profilesOf(topics).find((p) => p.profileId === id)?.name ?? `profil ${id}`;
  const last = log.filter((m) => m.topic === "smartmirror/camera/event/recognition").at(-1);

  useEffect(() => {
    if (!devMode) return;
    const renew = () => send("camera", "mode", { mode: devMode });
    renew();
    setStream((n) => n + 1);        // a new address, so that the browser asks again
    const timer = window.setInterval(renew, RENEW_MS);
    return () => {
      window.clearInterval(timer);
      send("camera", "mode", { mode: null });
    };
  }, [devMode]);

  return (
    <Card title="Kamera" online={online} note={MODES[String(state.mode)] ?? "neběží"}>
      <div className="row wrap">
        <Toggle on={devMode !== null} disabled={!online} label="Dev režim"
          onChange={(on) => setDevMode(on ? "learn" : null)} />
        <span>živý obraz</span>
        <button type="button" disabled={!devMode} onClick={() => setDevMode("learn")}>Obličej</button>
        <button type="button" disabled={!devMode} onClick={() => setDevMode("gesture")}>Prsty</button>
      </div>
      {devMode && <img className="camera" src={`/api/camera/stream?${stream}`} alt="Živý obraz z kamery" />}
      <p className="note">
        {state.presenceDriven === false
          ? `Vidí ${state.mode === "gesture" ? `prstů: ${state.fingerCount ?? 0}` : nameOf(state.detectedProfileId)}, ${state.fps} snímků/s.`
          : !last ? "Zatím nikoho nehledala."
            : last.payload.profileId == null ? `Naposledy nikoho nepoznala (${last.time}).`
              : `Naposledy poznala: ${nameOf(last.payload.profileId)} (${last.time}).`}
      </p>
      <div className="row wrap">
        <span>Předstírat prsty</span>
        {[2, 3, 0].map((fingers) => (
          <button key={fingers} type="button" disabled={state.mode !== "gesture"}
            onClick={() => run("camera", "pretend", { fingers })}>
            {fingers === 0 ? "ruka dolů" : fingers}
          </button>
        ))}
      </div>
      {error}
    </Card>
  );
}
