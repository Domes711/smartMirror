// Pretend sensors: put somebody in front of the mirror and see what the radar,
// the distance sensor and presence make of it.
import { useEffect, useState, type MouseEvent } from "react";
import { isOnline, send, type Topics } from "../api";
import { Card, Toggle, useCommand } from "../ui";

// The map shows 2.2 m to each side and 3 m away from the mirror.
const HALF_WIDTH_MM = 2200;
const DEPTH_MM = 3000;
const RENEW_MS = 2000;      // a live stream ends after 6 s without a renewal

const left = (x: number) => `${50 + (x / HALF_WIDTH_MM) * 50}%`;
const top = (y: number) => `${(y / DEPTH_MM) * 100}%`;

type Point = [number, number];

function RadarMap({ topics, person, live, onPlace }: {
  topics: Topics;
  person: Point | null;
  live: boolean;
  onPlace: (person: Point) => void;
}) {
  const zone = topics["smartmirror/radar/config/set"]?.zone as { x: number; y: number } | undefined;
  const targets = (topics["smartmirror/radar/stream"]?.targets ?? []) as number[][];
  const place = (event: MouseEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    onPlace([
      Math.round((((event.clientX - box.left) / box.width) * 2 - 1) * HALF_WIDTH_MM),
      Math.round(((event.clientY - box.top) / box.height) * DEPTH_MM),
    ]);
  };
  return (
    <div className="map" onClick={place} role="img" aria-label="Mapa radaru, zrcadlo je nahoře">
      <span className="axis" />
      {zone && <span className="zone" style={{
        left: left(-zone.x), width: `${(zone.x / HALF_WIDTH_MM) * 100}%`, height: top(zone.y),
      }} />}
      {person && <span className="person" style={{ left: left(person[0]), top: top(person[1]) }} />}
      {live && targets.map(([x, y], i) => <span key={i} className="seen" style={{ left: left(x), top: top(y) }} />)}
    </div>
  );
}

export function Sensors({ topics }: { topics: Topics }) {
  const [person, setPerson] = useState<Point | null>(null);
  const [cm, setCm] = useState<number | null>(null);
  const [live, setLive] = useState(false);
  const { run, error } = useCommand();
  const present = topics["smartmirror/presence/state"]?.present === true;

  const placePerson = (point: Point | null) => {
    setPerson(point);
    run("radar", "pretend", { targets: point ? [[...point, 0]] : [] });
  };
  const placeAt = (distance: number | null) => {
    setCm(distance);
    run("distance", "pretend", { cm: distance });
  };

  useEffect(() => {
    if (!live) return;
    const switchStreams = (active: boolean) =>
      ["radar", "distance"].forEach((name) => send(name, "stream", { active }));
    switchStreams(true);
    const timer = window.setInterval(() => switchStreams(true), RENEW_MS);
    return () => {
      window.clearInterval(timer);
      switchStreams(false);
    };
  }, [live]);

  const measured = topics["smartmirror/distance/stream"]?.cm;
  return (
    <Card title="Senzory" online={isOnline(topics, "presence")}
      note={present ? "někdo je u zrcadla" : "nikdo tu není"}>
      <div className="row wrap">
        <button type="button" onClick={() => { placePerson([0, 900]); placeAt(25); }}>Někdo přišel</button>
        <button type="button" onClick={() => { placePerson(null); placeAt(null); }}>Odešel</button>
        <label className="row">
          <Toggle on={live} onChange={setLive} label="Živá data" /> živá data
        </label>
      </div>
      {["radar", "distance"].map((name) => {
        const state = topics[`smartmirror/${name}/state`] ?? {};
        const online = isOnline(topics, name);
        return (
          <div className="row" key={name}>
            <Toggle on={online && state.active === true} disabled={!online} label={`Zapnout ${name}`}
              onChange={(active) => run(name, "active", { active })} />
            <strong>{name}</strong>
            <span className="note">
              {!online ? "neběží" : state.active !== true ? "vypnutý" : state.present ? "někoho vidí" : "nikoho nevidí"}
            </span>
          </div>
        );
      })}
      <RadarMap topics={topics} person={person} live={live} onPlace={placePerson} />
      <p className="note">Klikni, kde člověk stojí. Čárkovaně je skutečné místo, žlutě to, co radar po kalibraci hlásí.</p>
      <label className="slider">
        <span>Vzdálenost</span>
        <input type="range" min={5} max={300} value={cm ?? 300}
          onChange={(e) => setCm(Number(e.target.value))}
          onPointerUp={(e) => placeAt(Number(e.currentTarget.value))}
          onKeyUp={(e) => placeAt(Number(e.currentTarget.value))} />
        <output>{cm ?? "nic"}</output>
      </label>
      {live && <p className="note">Senzor naměřil {typeof measured === "number" ? `${measured} cm` : "nic"}.</p>}
      <div className="row wrap">
        <span>Kalibrace radaru</span>
        <button type="button" onClick={() => run("radar", "calibrate", { action: "center" })}>Střed</button>
        <button type="button" onClick={() => run("radar", "calibrate", { action: "axis" })}>Strany</button>
        <button type="button" onClick={() => run("radar", "calibrate", { action: "background" })}>Prázdná místnost (10 s)</button>
      </div>
      {error}
    </Card>
  );
}
