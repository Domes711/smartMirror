import type { WakeWorkflowState } from "../hooks/useWakeWorkflow";

function formatCountdown(ms: number | null): string | null {
  if (ms === null) return null;
  const s = ms / 1000;
  return s >= 10 ? `${Math.ceil(s)}s` : `${s.toFixed(1)}s`;
}

function StepBox({
  label,
  sub,
  active,
  inferred,
  countdownMs,
}: {
  label: string;
  sub?: string;
  active: boolean;
  inferred?: boolean;
  /** When set, this step is "active but winding down" — e.g. a sensor still
   * reports present only because its own absence timeout hasn't elapsed
   * yet. Shown as a ticking countdown badge instead of the plain dot. */
  countdownMs?: number | null;
}) {
  const countingDown = countdownMs != null;
  return (
    <div
      style={{
        position: "relative",
        padding: "11px 13px",
        borderRadius: 12,
        border: `1px solid ${active ? "var(--butter-line)" : "var(--line)"}`,
        background: active ? "var(--butter)" : "var(--paper-2)",
        boxShadow: active ? "0 2px 14px -2px rgba(240,173,51,.5)" : "none",
        transition: "background .25s ease, border-color .25s ease, box-shadow .25s ease, transform .25s ease",
        transform: active ? "translateY(-1px)" : "none",
        minWidth: 0,
        overflow: "hidden",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
        <span
          style={{
            width: 6,
            height: 6,
            borderRadius: "50%",
            flex: "0 0 auto",
            background: active ? "var(--butter-ink)" : "var(--mute)",
            boxShadow: active ? "0 0 5px 1px rgba(107,98,18,.5)" : "none",
            transition: "background .25s ease",
          }}
        />
        <span
          style={{
            fontSize: 12.5,
            fontWeight: 600,
            color: active ? "var(--butter-ink)" : "var(--ink-2)",
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
            minWidth: 0,
            flex: "1 1 auto",
            transition: "color .25s ease",
          }}
        >
          {label}
        </span>
        {countingDown && (
          <span
            style={{
              fontFamily: "var(--mono)",
              fontSize: 10,
              fontWeight: 700,
              color: "var(--butter-ink)",
              background: "rgba(255,255,255,.5)",
              borderRadius: 999,
              padding: "1px 6px",
              flex: "0 0 auto",
            }}
          >
            {formatCountdown(countdownMs!)}
          </span>
        )}
      </div>
      {(sub || inferred) && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 5,
            marginTop: 3,
            marginLeft: 13,
            minWidth: 0,
          }}
        >
          {sub && (
            <span
              style={{
                fontFamily: "var(--mono)",
                fontSize: 10,
                color: active ? "var(--butter-ink)" : "var(--mute)",
                opacity: active ? 0.75 : 1,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
                minWidth: 0,
                transition: "color .25s ease",
              }}
            >
              {sub}
            </span>
          )}
          {inferred && (
            <span
              style={{
                fontFamily: "var(--mono)",
                fontSize: 8,
                letterSpacing: ".03em",
                textTransform: "uppercase",
                color: active ? "var(--butter-ink)" : "var(--mute)",
                opacity: active ? 0.75 : 1,
                border: `1px solid ${active ? "var(--butter-ink)" : "var(--line)"}`,
                borderRadius: 999,
                padding: "1px 5px",
                flex: "0 0 auto",
              }}
            >
              inferred
            </span>
          )}
        </div>
      )}
    </div>
  );
}

function Arrow({ active, horizontal }: { active: boolean; horizontal?: boolean }) {
  return (
    <svg
      width={horizontal ? 22 : 14}
      height={horizontal ? 14 : 22}
      viewBox={horizontal ? "0 0 22 14" : "0 0 14 22"}
      style={{ flex: "0 0 auto", transition: "opacity .25s ease", opacity: active ? 1 : 0.5 }}
    >
      {horizontal ? (
        <path
          d="M1 7 H18 M13 2 L18 7 L13 12"
          fill="none"
          stroke={active ? "var(--butter-line)" : "var(--line)"}
          strokeWidth={1.6}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : (
        <path
          d="M7 1 V18 M2 13 L7 18 L12 13"
          fill="none"
          stroke={active ? "var(--butter-line)" : "var(--line)"}
          strokeWidth={1.6}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
    </svg>
  );
}

function Rail({ active }: { active: boolean }) {
  return (
    <div style={{ display: "flex", justifyContent: "center", padding: "2px 0" }}>
      <Arrow active={active} />
    </div>
  );
}

function GroupLabel({ children }: { children: string }) {
  return (
    <div
      style={{
        fontFamily: "var(--mono)",
        fontSize: 9.5,
        letterSpacing: ".06em",
        textTransform: "uppercase",
        color: "var(--mute)",
        marginBottom: 6,
      }}
    >
      {children}
    </div>
  );
}

export interface WorkflowTimers {
  /** Radar: ms left before its 60s ABSENCE_TIMEOUT_SEC fires (still
   * reporting "present" with nobody currently in the zone). */
  radarAbsenceMs: number | null;
  /** Distance: ms left before absent_after_n consecutive far readings
   * flip it to absent. */
  distanceAbsenceMs: number | null;
  /** Display: ms left before the scheduled "absent -> standby" fires. */
  displayStandbyMs: number | null;
  /** Camera: ms left in the 5s face-detection window. */
  faceWindowMs: number | null;
}

export function WorkflowPanel({ wf, timers }: { wf: WakeWorkflowState; timers: WorkflowTimers }) {
  const a = wf.active;

  return (
    <div
      style={{
        border: "1px solid var(--line)",
        borderRadius: 16,
        padding: "16px 16px 18px",
        marginBottom: 20,
        background: "var(--paper)",
      }}
    >
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", marginBottom: 14 }}>
        <p
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            letterSpacing: 1,
            textTransform: "uppercase",
            color: "var(--mute)",
            margin: 0,
          }}
        >
          Workflow
        </p>
        <p style={{ fontSize: 12, color: "var(--ink-2)", margin: 0 }}>
          wake-up and face recognition
        </p>
      </div>

      {/* Sensors feeding the AND combiner */}
      <GroupLabel>sensors</GroupLabel>
      <div style={{ display: "grid", gridTemplateColumns: "1fr auto 1fr", gap: 10, alignItems: "center" }}>
        <StepBox
          label="Radar"
          sub="radar/presence"
          active={a.radarPresence}
          countdownMs={timers.radarAbsenceMs}
        />
        <span
          style={{
            fontFamily: "var(--mono)",
            fontSize: 10,
            fontWeight: 700,
            color: a.radarPresence && a.distancePresence ? "var(--butter-ink)" : "var(--mute)",
            letterSpacing: ".04em",
          }}
        >
          AND
        </span>
        <StepBox
          label="Distance"
          sub="distance/presence"
          active={a.distancePresence}
          countdownMs={timers.distanceAbsenceMs}
        />
      </div>

      <Rail active={a.globalPresence} />

      <StepBox label="Presence (combined)" sub="global/presence" active={a.globalPresence} />

      <Rail active={a.globalPresence} />

      {/* Fan-out to display, core scanning, camera face mode */}
      <GroupLabel>reactions</GroupLabel>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
        <StepBox
          label="Display"
          sub="on"
          active={a.displayOn}
          countdownMs={timers.displayStandbyMs}
        />
        <StepBox label="Core" sub="scanning animation" active={a.coreScanning} inferred />
        <StepBox
          label="Camera"
          sub="mode = face"
          active={a.cameraFace}
          countdownMs={a.cameraFace ? timers.faceWindowMs : null}
        />
      </div>

      <Rail active={a.recognized || a.gesture} />

      {/* Outcome: recognized, or timeout -> gesture */}
      <GroupLabel>outcome</GroupLabel>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        <StepBox
          label="Recognized"
          sub={wf.recognizedUser ? `user: ${wf.recognizedUser}` : "camera/recognition"}
          active={a.recognized}
        />
        <StepBox label="Not recognized → gesture" sub="timeout 5s → gesture" active={a.gesture} />
      </div>
    </div>
  );
}
