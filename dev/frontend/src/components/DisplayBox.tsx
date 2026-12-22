import { OFF_DELAY_MAX_S, OFF_DELAY_MIN_S, POWER_ON, type DisplayState } from "../utils/displaySim";

// Read-only — this box only visualizes the monitor's current state (as the
// real app/MQTT would set it); it doesn't let you drive the display from
// here, so the slider never responds to a click or drag.
function Slider({
  label,
  value,
  min,
  max,
  fmt,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  fmt?: (v: number) => string;
}) {
  return (
    <div style={{ marginTop: 10 }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          fontFamily: "var(--mono)",
          fontSize: 11,
          color: "var(--mute)",
          marginBottom: 4,
        }}
      >
        <span>{label}</span>
        <span style={{ color: "var(--ink)" }}>{fmt ? fmt(value) : value}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        value={value}
        disabled
        readOnly
        style={{ width: "100%", accentColor: "var(--mute)", pointerEvents: "none" }}
      />
    </div>
  );
}

export function DisplayBox({ state }: { state: DisplayState }) {
  const isOn = state.power === POWER_ON;

  // Rough visual stand-in for what the monitor would actually look like:
  // brightness drives lightness, R/G/B gain (0-100, 100 = neutral) tints
  // the panel. Pure decoration — no VCP math to be faithful to here, the
  // real daemon doesn't render anything either.
  const r = Math.round(255 * ((state.red ?? 100) / 100) * (state.brightness / 100));
  const g = Math.round(255 * ((state.green ?? 100) / 100) * (state.brightness / 100));
  const b = Math.round(255 * ((state.blue ?? 100) / 100) * (state.brightness / 100));
  const screenColor = isOn ? `rgb(${r}, ${g}, ${b})` : "#000";

  return (
    <div>
      <div
        style={{
          position: "relative",
          width: "100%",
          aspectRatio: "16 / 9",
          borderRadius: 16,
          overflow: "hidden",
          background: screenColor,
          border: "1px solid #20211d",
          transition: "background .2s",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        {!isOn && (
          <span
            style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              letterSpacing: ".08em",
              textTransform: "uppercase",
              color: "rgba(233,232,221,.4)",
            }}
          >
            standby
          </span>
        )}
      </div>

      <Slider label="Brightness" value={state.brightness} min={0} max={100} fmt={(v) => `${v}%`} />
      <Slider label="Contrast" value={state.contrast} min={0} max={100} fmt={(v) => `${v}%`} />
      <Slider label="Red gain" value={state.red ?? 100} min={0} max={100} />
      <Slider label="Green gain" value={state.green ?? 100} min={0} max={100} />
      <Slider label="Blue gain" value={state.blue ?? 100} min={0} max={100} />
      <Slider
        label="Off delay (presence → standby)"
        value={state.off_delay_s}
        min={OFF_DELAY_MIN_S}
        max={OFF_DELAY_MAX_S}
        fmt={(v) => `${v}s`}
      />
    </div>
  );
}
