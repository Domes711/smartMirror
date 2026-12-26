// The monitor: what it really shows, and the settings of the shown profile.
import { useEffect, useState } from "react";
import { isOnline, type Topics } from "../api";
import { Card, Toggle, useCommand } from "../ui";

// setting -> [label, the same thing in display/state]
const SLIDERS: Record<string, [string, string]> = {
  brightnessDay: ["Jas", "brightness"],
  contrast: ["Kontrast", "contrast"],
  red: ["Červená", "red"],
  green: ["Zelená", "green"],
  blue: ["Modrá", "blue"],
};

/** Sends the value when it is released, not on every move. */
function Slider({ label, value, onDone }: {
  label: string;
  /** Undefined when nobody set it and the monitor is off. */
  value: number | undefined;
  onDone: (value: number) => void;
}) {
  const [shown, setShown] = useState(value ?? 0);
  useEffect(() => setShown(value ?? 0), [value]);
  const done = () => value !== undefined && shown !== value && onDone(shown);
  return (
    <label className="slider">
      <span>{label}</span>
      <input type="range" min={0} max={100} value={shown} disabled={value === undefined}
        onChange={(e) => setShown(Number(e.target.value))}
        onPointerUp={done} onKeyUp={done} onBlur={done} />
      <output>{value === undefined ? "?" : shown}</output>
    </label>
  );
}

export function Display({ topics }: { topics: Topics }) {
  const { run, error } = useCommand();
  const online = isOnline(topics, "display");
  const state = topics["smartmirror/display/state"] ?? {};
  const config = topics["smartmirror/display/config/set"];
  const active = online && state.active === true;
  const color = (name: string) =>
    Math.round(2.55 * Number(state[name] ?? 100) * (Number(state.brightness ?? 100) / 100));

  return (
    <Card title="Monitor" online={online} note={config && `nastavení profilu ${config.profileId}`}>
      <div className="row">
        <Toggle on={active} label="Zapnout monitor" disabled={!online}
          onChange={(on) => run("display", "active", { active: on })} />
        <span>{active ? "svítí" : "zhasnutý"}</span>
      </div>
      <div className="screen" style={{
        background: active ? `rgb(${color("red")}, ${color("green")}, ${color("blue")})` : "#000",
      }}>
        {active ? `skutečný jas ${state.brightness ?? "?"} %` : "zhasnuto"}
      </div>
      {Object.entries(SLIDERS).map(([key, [label, real]]) => (
        <Slider key={key} label={label}
          value={(config?.[key] ?? state[real]) as number | undefined}
          onDone={(value) => run("data", "config-save", {
            device: "display", profileId: config.profileId, values: { [key]: value },
          })} />
      ))}
      {error}
    </Card>
  );
}
