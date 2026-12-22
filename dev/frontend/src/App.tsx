import { useCallback, useEffect, useRef, useState } from "react";
import { connectMqtt, isConnected, publish, resolveMqttUrl } from "./utils/mqtt";
import { DEVICES } from "./utils/devices";
import { RadarBox } from "./components/RadarBox";
import { useRadarSimulator } from "./hooks/useRadarSimulator";
import { DistanceBox } from "./components/DistanceBox";
import { useDistanceSimulator } from "./hooks/useDistanceSimulator";
import { CameraBox, useCameraBoxState } from "./components/CameraBox";
import { DisplayBox } from "./components/DisplayBox";
import { useDisplaySimulator } from "./hooks/useDisplaySimulator";
import { POWER_ON } from "./utils/displaySim";
import { WorkflowPanel } from "./components/WorkflowPanel";
import { useWakeWorkflow } from "./hooks/useWakeWorkflow";

const MAX_LOG = 200;

interface LogEntry {
  t: string;
  topic: string;
  payload: string;
}

function timestamp(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(d.getSeconds()).padStart(2, "0")}.${String(d.getMilliseconds()).padStart(3, "0")}`;
}

function Toggle({ on, onClick }: { on: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      style={{
        width: 48,
        height: 28,
        flex: "0 0 auto",
        borderRadius: 999,
        border: `1px solid ${on ? "var(--ink)" : "var(--line)"}`,
        background: on ? "var(--ink)" : "var(--paper-3)",
        position: "relative",
        cursor: "pointer",
        transition: ".18s",
        padding: 0,
      }}
    >
      <span
        style={{
          position: "absolute",
          top: 2,
          left: on ? 22 : 2,
          width: 22,
          height: 22,
          borderRadius: "50%",
          background: on ? "var(--paper)" : "var(--ink)",
          transition: ".18s",
        }}
      />
    </button>
  );
}

function DeviceBox({
  active,
  onToggle,
  label,
  sub,
}: {
  active: boolean;
  onToggle: () => void;
  label: string;
  sub: string;
}) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 14,
        padding: "16px 18px",
        borderRadius: 16,
        border: "1px solid var(--line)",
        background: active ? "var(--paper-2)" : "var(--paper)",
        transition: "background .18s",
      }}
    >
      <span
        style={{
          width: 9,
          height: 9,
          borderRadius: "50%",
          background: active ? "var(--green)" : "var(--mute)",
          flex: "0 0 auto",
        }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 15, fontWeight: 600 }}>{label}</div>
        <div
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--mute)",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {sub}
        </div>
      </div>
      <span
        style={{
          fontFamily: "var(--mono)",
          fontSize: 11,
          color: active ? "var(--green)" : "var(--mute)",
          minWidth: 50,
          textAlign: "right",
        }}
      >
        {active ? "online" : "offline"}
      </span>
      <Toggle on={active} onClick={onToggle} />
    </div>
  );
}

// Every simulated device defaults to online, same as a real daemon would be
// right after it starts — the user flips one off deliberately to test the
// "offline" path instead of starting from an all-dark board every reload.
const DEFAULT_ACTIVE: Record<string, boolean> = Object.fromEntries(
  DEVICES.map((d) => [d.id, true])
);

function RadarCard({ sim, onToggle, onSetPerson }: {
  sim: ReturnType<typeof useRadarSimulator>["state"];
  onToggle: () => void;
  onSetPerson: (pos: { x: number; y: number } | null) => void;
}) {
  return (
    <div
      style={{
        padding: "16px 18px",
        borderRadius: 16,
        border: "1px solid var(--line)",
        background: sim.active ? "var(--paper-2)" : "var(--paper)",
        transition: "background .18s",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 14 }}>
        <span
          style={{
            width: 9,
            height: 9,
            borderRadius: "50%",
            background: sim.active ? (sim.present ? "var(--signal)" : "var(--green)") : "var(--mute)",
            flex: "0 0 auto",
          }}
        />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 600 }}>Radar</div>
          <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--mute)" }}>
            LD2450 · UART {sim.active && sim.present ? "· presence" : ""}
          </div>
        </div>
        <span
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: sim.active ? "var(--green)" : "var(--mute)",
            minWidth: 50,
            textAlign: "right",
          }}
        >
          {sim.active ? "online" : "offline"}
        </span>
        <Toggle on={sim.active} onClick={onToggle} />
      </div>
      {sim.active && <RadarBox sim={sim} onSetPerson={onSetPerson} />}
    </div>
  );
}

function DistanceCard({ sim, onToggle, onSetPersonCm }: {
  sim: ReturnType<typeof useDistanceSimulator>["state"];
  onToggle: () => void;
  onSetPersonCm: (cm: number | null) => void;
}) {
  return (
    <div
      style={{
        padding: "16px 18px",
        borderRadius: 16,
        border: "1px solid var(--line)",
        background: sim.active ? "var(--paper-2)" : "var(--paper)",
        transition: "background .18s",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 14 }}>
        <span
          style={{
            width: 9,
            height: 9,
            borderRadius: "50%",
            background: sim.active ? (sim.present ? "var(--signal)" : "var(--green)") : "var(--mute)",
            flex: "0 0 auto",
          }}
        />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 600 }}>Distance</div>
          <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--mute)" }}>
            HC-SR04 · GPIO {sim.personCm != null ? `· ${sim.personCm} cm` : ""}
          </div>
        </div>
        <span
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: sim.active ? "var(--green)" : "var(--mute)",
            minWidth: 50,
            textAlign: "right",
          }}
        >
          {sim.active ? "online" : "offline"}
        </span>
        <Toggle on={sim.active} onClick={onToggle} />
      </div>
      {sim.active && <DistanceBox sim={sim} onSetPersonCm={onSetPersonCm} />}
    </div>
  );
}

function CameraCard({
  cam,
}: {
  cam: ReturnType<typeof useCameraBoxState>;
}) {
  const { state, uiActive, setUiActive, detectionMode, setDetectionMode } = cam;
  return (
    <div
      style={{
        padding: "16px 18px",
        borderRadius: 16,
        border: "1px solid var(--line)",
        background: uiActive ? "var(--paper-2)" : "var(--paper)",
        transition: "background .18s",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 14 }}>
        <span
          style={{
            width: 9,
            height: 9,
            borderRadius: "50%",
            background: uiActive ? "var(--green)" : "var(--mute)",
            flex: "0 0 auto",
          }}
        />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 600 }}>Camera</div>
          <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--mute)" }}>
            Webcam · face/gesture · mode: {state.mode}
          </div>
        </div>
        <span
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: uiActive ? "var(--green)" : "var(--mute)",
            minWidth: 50,
            textAlign: "right",
          }}
        >
          {uiActive ? "online" : "offline"}
        </span>
        <Toggle on={uiActive} onClick={() => setUiActive(!uiActive)} />
      </div>
      <CameraBox
        state={state}
        uiActive={uiActive}
        detectionMode={detectionMode}
        onSetDetectionMode={setDetectionMode}
      />
    </div>
  );
}

function DisplayCard({ disp }: { disp: ReturnType<typeof useDisplaySimulator> }) {
  const { state, active } = disp.state;
  const isOn = active && state.power === POWER_ON;
  return (
    <div
      style={{
        padding: "16px 18px",
        borderRadius: 16,
        border: "1px solid var(--line)",
        background: active ? "var(--paper-2)" : "var(--paper)",
        transition: "background .18s",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 14 }}>
        <span
          style={{
            width: 9,
            height: 9,
            borderRadius: "50%",
            background: active ? (isOn ? "var(--green)" : "var(--mute)") : "var(--mute)",
            flex: "0 0 auto",
          }}
        />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 15, fontWeight: 600 }}>Display</div>
          <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--mute)" }}>
            Dell U2515H · DDC/CI {active ? (isOn ? "· zapnuto" : "· standby") : ""}
          </div>
        </div>
        <span
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: active ? "var(--green)" : "var(--mute)",
            minWidth: 50,
            textAlign: "right",
          }}
        >
          {active ? "online" : "offline"}
        </span>
        <Toggle on={active} onClick={() => disp.setActive(!active)} />
      </div>
      {active && <DisplayBox state={state} />}
    </div>
  );
}

export default function App() {
  const [connected, setConnected] = useState(false);
  const [active, setActive] = useState<Record<string, boolean>>(DEFAULT_ACTIVE);
  const [log, setLog] = useState<LogEntry[]>([]);
  const logBoxRef = useRef<HTMLDivElement>(null);
  const radar = useRadarSimulator();
  const distance = useDistanceSimulator();
  const camera = useCameraBoxState();
  const display = useDisplaySimulator();
  const workflow = useWakeWorkflow();

  const onMessage = useCallback(
    (topic: string, payload: string) => {
      setLog((prev) => {
        const next = [...prev, { t: timestamp(), topic, payload }];
        return next.length > MAX_LOG ? next.slice(next.length - MAX_LOG) : next;
      });

      radar.onMessage(topic, payload);
      distance.onMessage(topic, payload);
      camera.onMessage(topic, payload);
      display.onMessage(topic, payload);
      workflow.onMessage(topic, payload);

      // Mirror back any retained status this box didn't itself just publish
      // (e.g. the real daemon came online, or another simulator instance is
      // open) so the toggle reflects broker truth, not local-only state.
      const device = DEVICES.find((d) => d.statusTopic === topic);
      if (!device) return;
      try {
        const data = JSON.parse(payload);
        const isActive =
          typeof data.active === "boolean" ? data.active
          : data.camera_open !== undefined ? !!data.camera_open
          : data.power !== undefined ? data.power === "on"
          : undefined;
        if (isActive !== undefined) {
          setActive((prev) => (prev[device.id] === isActive ? prev : { ...prev, [device.id]: isActive }));
        }
      } catch {
        // non-JSON payload on a topic we don't otherwise care about — ignore
      }
    },
    [radar, distance, camera, display, workflow]
  );

  // connectMqtt() runs once; onMessage's closure changes every render (it
  // captures `radar`, `active`, …), so route through a ref rather than
  // re-wiring the mqtt.js client just to keep the latest closure.
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  useEffect(() => {
    connectMqtt({
      onConnect: () => {
        setConnected(true);
        // Announce every device as online the moment the simulator comes up
        // — matches a real daemon publishing its retained status on start.
        for (const d of DEVICES) {
          publish(d.statusTopic, d.buildPayload(true), true);
        }
      },
      onClose: () => setConnected(false),
      onMessage: (topic, payload) => onMessageRef.current(topic, payload),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    logBoxRef.current?.scrollTo({ top: logBoxRef.current.scrollHeight });
  }, [log]);

  const toggle = (id: string) => {
    const device = DEVICES.find((d) => d.id === id)!;
    const next = !active[id];
    setActive((prev) => ({ ...prev, [id]: next }));
    publish(device.statusTopic, device.buildPayload(next), true);
  };

  return (
    <div
      style={{
        minHeight: "100vh",
        padding: "28px 32px 40px",
        display: "flex",
        flexDirection: "column",
      }}
    >
      <p
        style={{
          fontFamily: "var(--mono)",
          fontSize: 11,
          letterSpacing: 1,
          textTransform: "uppercase",
          color: "var(--mute)",
          margin: "0 0 6px",
        }}
      >
        Smart Mirror · HW Simulator
      </p>
      <h1 style={{ fontFamily: "var(--grotesk)", fontSize: 26, fontWeight: 700, margin: "0 0 20px" }}>
        Hardware
      </h1>

      <div
        style={{
          flex: 1,
          minHeight: 0,
          display: "grid",
          gridTemplateColumns: "3fr 7fr",
          gap: 28,
        }}
      >
        <div style={{ display: "flex", flexDirection: "column", minHeight: 0, minWidth: 0 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 10, marginBottom: 20 }}>
            <RadarCard sim={radar.state} onToggle={() => radar.setActive(!radar.state.active)} onSetPerson={radar.setPerson} />
            <DistanceCard sim={distance.state} onToggle={() => distance.setActive(!distance.state.active)} onSetPersonCm={distance.setPersonCm} />
            <CameraCard cam={camera} />
            <DisplayCard disp={display} />
            {DEVICES.map((d) => (
              <DeviceBox
                key={d.id}
                label={d.label}
                sub={d.sub}
                active={!!active[d.id]}
                onToggle={() => toggle(d.id)}
              />
            ))}
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 10,
              padding: "12px 2px",
              borderTop: "1px solid var(--line)",
              borderBottom: "1px solid var(--line)",
            }}
          >
            <span
              style={{
                width: 9,
                height: 9,
                borderRadius: "50%",
                background: connected ? "var(--green)" : "var(--signal)",
              }}
            />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 13, fontWeight: 600 }}>MQTT broker</div>
              <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--mute)" }}>
                {resolveMqttUrl()}
              </div>
            </div>
            <span
              style={{
                fontFamily: "var(--mono)",
                fontSize: 11,
                color: connected ? "var(--green)" : "var(--signal)",
              }}
            >
              {connected ? "connected" : "disconnected"}
            </span>
          </div>

          <p style={{ fontFamily: "var(--mono)", fontSize: 10.5, color: "var(--mute)", marginTop: 10 }}>
            {isConnected() ? "" : "mosquitto not running? run dev/run.sh"}
          </p>
        </div>

        <div style={{ display: "flex", flexDirection: "column", minHeight: 0, minWidth: 0 }}>
          <WorkflowPanel
            wf={workflow.state}
            timers={{
              radarAbsenceMs: radar.state.absenceRemainingMs,
              distanceAbsenceMs: distance.state.absenceRemainingMs,
              displayStandbyMs: display.state.standbyRemainingMs,
              faceWindowMs: workflow.state.faceWindowRemainingMs,
            }}
          />

          <p
            style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              letterSpacing: 1,
              textTransform: "uppercase",
              color: "var(--mute)",
              margin: "0 0 8px",
            }}
          >
            Provoz na brokeru ({log.length})
          </p>
          <div
            ref={logBoxRef}
            style={{
              flex: 1,
              minHeight: 0,
              background: "#0c0d0b",
              borderRadius: 12,
              padding: 12,
              fontFamily: "var(--mono)",
              fontSize: 11.5,
              color: "#cfcec2",
              overflowY: "auto",
              overflowX: "auto",
            }}
          >
            {log.length === 0 && <div style={{ color: "#6f6e66" }}>— waiting for messages —</div>}
            {log.map((m, i) => (
              <div
                key={i}
                style={{
                  display: "flex",
                  gap: 10,
                  padding: "3px 0",
                  whiteSpace: "nowrap",
                  width: "max-content",
                }}
              >
                <span style={{ color: "#6f6e66", flex: "0 0 auto" }}>{m.t}</span>
                <span style={{ color: "#9fd9b0", flex: "0 0 auto" }}>{m.topic}</span>
                <span style={{ color: "#b9b8ad" }}>{m.payload}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
