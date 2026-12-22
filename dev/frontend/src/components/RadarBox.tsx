import { useRef } from "react";
import type { RadarSimState } from "../hooks/useRadarSimulator";

// Same map scale/projection as frontend/src/screens/dev/Radar.tsx, so the
// two maps read identically.
const HX = 2.2; // half-width metres
const MY = 3; // reach metres
const xP = (m: number) => 50 + (m / HX) * 50;
const yP = (m: number) => (m / MY) * 100;

export function RadarBox({
  sim,
  onSetPerson,
}: {
  sim: RadarSimState;
  onSetPerson: (pos: { x: number; y: number } | null) => void;
}) {
  const mapRef = useRef<HTMLDivElement>(null);

  const zoneXm = sim.config.zone.x / 1000;
  const zoneYm = sim.config.zone.y / 1000;
  const zl = xP(-zoneXm);
  const zr = xP(zoneXm);

  const toRawMm = (e: React.MouseEvent<HTMLDivElement>): { x: number; y: number } | null => {
    const rect = mapRef.current?.getBoundingClientRect();
    if (!rect) return null;
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    const xm = ((px * 100 - 50) / 50) * HX;
    const ym = py * MY;
    if (ym <= 0) return null;
    return { x: Math.round(xm * 1000), y: Math.round(ym * 1000) };
  };

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    // Clicking the existing dot removes the person; clicking elsewhere
    // places/moves them — toggling avoids needing a separate "remove" button.
    const pos = toRawMm(e);
    if (!pos) return;
    if (sim.personRaw) {
      const dx = pos.x - sim.personRaw.x;
      const dy = pos.y - sim.personRaw.y;
      if (Math.hypot(dx, dy) < 120) {
        onSetPerson(null);
        return;
      }
    }
    onSetPerson(pos);
  };

  const handleDrag = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.buttons !== 1) return; // only while the primary button is held
    const pos = toRawMm(e);
    if (pos) onSetPerson(pos);
  };

  // Raw click position (pre-axis-correction) vs. what the pipeline actually
  // produced after apply_axis + smoothing — shown together so calibration
  // (x_offset / invert_x) visibly does something.
  const rawM = sim.personRaw ? { x: sim.personRaw.x / 1000, y: sim.personRaw.y / 1000 } : null;
  const smoothedM = sim.smoothedTarget
    ? { x: sim.smoothedTarget.x / 1000, y: sim.smoothedTarget.y / 1000 }
    : null;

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
        <div style={{ position: "absolute", left: 0, right: 0, top: "33.3%", borderTop: "1px dashed rgba(233,232,221,.12)" }} />
        <span style={{ position: "absolute", left: 8, top: "33.3%", transform: "translateY(-50%)", fontFamily: "var(--mono)", fontSize: 9, color: "rgba(233,232,221,.4)" }}>
          1 m
        </span>
        <div style={{ position: "absolute", top: 0, bottom: 0, left: "50%", borderLeft: "1px dashed rgba(233,232,221,.12)" }} />

        <div
          style={{
            position: "absolute",
            top: 0,
            left: `${zl}%`,
            width: `${zr - zl}%`,
            height: `${yP(zoneYm)}%`,
            border: "1px solid rgba(59,209,122,.7)",
            background: "rgba(59,209,122,.08)",
            pointerEvents: "none",
          }}
        >
          <span style={{ position: "absolute", bottom: 4, left: "50%", transform: "translateX(-50%)", fontFamily: "var(--mono)", fontSize: 9, color: "rgba(59,209,122,.9)", whiteSpace: "nowrap" }}>
            target zone
          </span>
        </div>

        {/* raw click (pre-correction) — ghost marker */}
        {rawM && (
          <span
            style={{
              position: "absolute",
              left: `${xP(rawM.x)}%`,
              top: `${yP(rawM.y)}%`,
              transform: "translate(-50%,-50%)",
              width: 18,
              height: 18,
              borderRadius: "50%",
              border: "1px dashed rgba(233,232,221,.5)",
              pointerEvents: "none",
            }}
          />
        )}

        {/* pipeline output (post-axis-correction + smoothing) */}
        {smoothedM && (
          <span
            style={{
              position: "absolute",
              left: `${xP(smoothedM.x)}%`,
              top: `${yP(smoothedM.y)}%`,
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
        click = place/remove person · drag = move
      </p>
    </div>
  );
}
