// The monitor: what it really shows, and the settings of the shown profile.
import { isOnline, type Topics } from "../api";
import { Card, Slider, Toggle, useCommand } from "../ui";

// setting -> [label, the same thing in display/state]
const SLIDERS: Record<string, [string, string]> = {
  brightnessDay: ["Jas", "brightness"],
  contrast: ["Kontrast", "contrast"],
  red: ["Červená", "red"],
  green: ["Zelená", "green"],
  blue: ["Modrá", "blue"],
};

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
