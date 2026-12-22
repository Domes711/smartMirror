import { useRef } from "react";
import type { DistanceSimState } from "../hooks/useDistanceSimulator";

// Same map scale/projection as RadarBox.tsx, for visual consistency — but
// HC-SR04 is a 1D sensor (distance straight ahead only), so the person is
// always pinned to the centre column (x = 0); only the click/drag Y
// position (distance) matters.
const MY_DEFAULT_M = 4; // reach metres, scaled to the configured max range
const xP = () => 50; // centre column, always

export function DistanceBox({
  sim,
  onSetPersonCm,
}: {
  sim: DistanceSimState;
  onSetPersonCm: (cm: number | null) => void;
}) {
  const mapRef = useRef<HTMLDivElement>(null);
  const maxRangeM = sim.config.max_range_cm / 100;
  const myM = Math.max(maxRangeM, MY_DEFAULT_M);
  const yP = (m: number) => (m / myM) * 100;

  const warnM = sim.config.warn_cm / 100;

  const toCm = (e: React.MouseEvent<HTMLDivElement>): number | null => {
    const rect = mapRef.current?.getBoundingClientRect();
    if (!rect) return null;
    const py = (e.clientY - rect.top) / rect.height;
    const ym = py * myM;
    if (ym <= 0) return null;
    return Math.round(ym * 100);
  };

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const cm = toCm(e);
    if (cm === null) return;
    if (sim.personCm !== null && Math.abs(cm - sim.personCm) < 8) {
      onSetPersonCm(null);
      return;
    }
    onSetPersonCm(cm);
  };

  const handleDrag = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.buttons !== 1) return;
    const cm = toCm(e);
    if (cm !== null) onSetPersonCm(cm);
  };

  return (
    <div>
      <div
        ref={mapRef}
        onClick={handleClick}
        onMouseMove={handleDrag}
        style={{
          position: "relative",
          width: "100%",
          aspectRatio: "1 / 1",
          borderRadius: 16,
          overflow: "hidden",
          background: "#0c0d0b",
          border: "1px solid #20211d",
          cursor: "crosshair",
        }}
      >
        <div style={{ position: "absolute", left: 0, right: 0, top: "25%", borderTop: "1px dashed rgba(233,232,221,.12)" }} />
        <span style={{ position: "absolute", left: 8, top: "25%", transform: "translateY(-50%)", fontFamily: "var(--mono)", fontSize: 9, color: "rgba(233,232,221,.4)" }}>
          1 m
        </span>
        <div style={{ position: "absolute", top: 0, bottom: 0, left: "50%", borderLeft: "1px dashed rgba(233,232,221,.12)" }} />

        {/* near zone — 0 to warn_cm, same visual language as radar's target zone */}
        <div
          style={{
            position: "absolute",
            top: 0,
            left: `${xP() - 14}%`,
            width: "28%",
            height: `${yP(warnM)}%`,
            border: "1px solid rgba(59,209,122,.7)",
            background: "rgba(59,209,122,.08)",
            pointerEvents: "none",
          }}
        >
          <span style={{ position: "absolute", bottom: 4, left: "50%", transform: "translateX(-50%)", fontFamily: "var(--mono)", fontSize: 9, color: "rgba(59,209,122,.9)", whiteSpace: "nowrap" }}>
            near
          </span>
        </div>

        {sim.personCm !== null && (
          <span
            style={{
              position: "absolute",
              left: `${xP()}%`,
              top: `${yP(sim.personCm / 100)}%`,
              transform: "translate(-50%,-50%)",
              width: 14,
              height: 14,
              borderRadius: "50%",
              background: "#ffc34d",
              boxShadow: "0 0 14px 3px rgba(255,195,77,.55)",
              pointerEvents: "none",
            }}
          />
        )}
      </div>

      <p style={{ fontFamily: "var(--mono)", fontSize: 10.5, color: "var(--mute)", margin: "8px 0 0" }}>
        click = place/remove person · drag = move (distance only, HC-SR04 is 1D)
      </p>
    </div>
  );
}
