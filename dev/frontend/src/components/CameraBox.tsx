import { useCallback, useEffect, useRef, useState } from "react";
import { rpcCall, handleRpcReply } from "../utils/mqttRpcClient";

/** The gateway dev/run.sh starts on :8000 — routes /stream.mjpg etc. on to
 * the real camera daemon on :8001. Same env-override pattern as
 * resolveMqttUrl() in mqtt.ts. */
function resolveMirrorHttp(): string {
  const env = import.meta.env.VITE_MIRROR_HTTP as string | undefined;
  if (env) return env;
  const host = typeof location !== "undefined" ? location.hostname : "127.0.0.1";
  return `http://${host}:8000`;
}

export interface CameraState {
  mode: string;
  camera_open: boolean;
  fps: number;
  detected_face: string | null;
  finger_count: number | null;
}

const DEFAULT_STATE: CameraState = {
  mode: "unknown",
  camera_open: false,
  fps: 0,
  detected_face: null,
  finger_count: null,
};

const TOPIC_STATE = "smartmirror/camera/state";

const RPC = {
  modeSet: "smartmirror/camera/rpc/mode/set",
  modeRenew: "smartmirror/camera/rpc/mode/renew",
  modeRelease: "smartmirror/camera/rpc/mode/release",
} as const;

// Must stay well under the backend's MANUAL_OVERRIDE_S (20s, see
// mode_controller.py) so a renewal always lands before the override expires
// — same value frontend/src/screens/dev/Camera.tsx uses.
const MODE_RENEW_MS = 10000;

export type DetectionMode = "face" | "gesture" | "off";

/** Parses the retained smartmirror/camera/state payload — call from the
 * app's shared onMessage dispatcher, same pattern as the radar/distance
 * simulators' onMessage. */
export function parseCameraState(topic: string, payload: string): CameraState | null {
  if (topic !== TOPIC_STATE) return null;
  try {
    const data = JSON.parse(payload);
    return {
      mode: data.mode ?? "unknown",
      camera_open: !!data.camera_open,
      fps: typeof data.fps === "number" ? data.fps : 0,
      detected_face: data.detected_face ?? null,
      finger_count: typeof data.finger_count === "number" ? data.finger_count : null,
    };
  } catch {
    return null;
  }
}

export function useCameraBoxState() {
  const [state, setState] = useState<CameraState>(DEFAULT_STATE);
  // This box's own on/off — UI-only (see devices.ts docstring): the camera
  // is a real daemon dev/run.sh already started, so there is nothing to
  // actually disconnect here. Flipping it off just stops showing the
  // stream/controls, same visual language as the other boxes' toggle.
  const [uiActive, setUiActive] = useState(true);
  const [detectionMode, setDetectionModeState] = useState<DetectionMode>("off");
  const renewTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  const onMessage = useCallback((topic: string, payload: string) => {
    if (handleRpcReply(topic, payload)) return;
    const next = parseCameraState(topic, payload);
    if (next) setState(next);
  }, []);

  const clearRenew = useCallback(() => {
    if (renewTimer.current) {
      clearInterval(renewTimer.current);
      renewTimer.current = null;
    }
  }, []);

  const setDetectionMode = useCallback(
    async (mode: DetectionMode) => {
      clearRenew();
      try {
        if (mode === "off") {
          await rpcCall(RPC.modeRelease);
        } else {
          await rpcCall(RPC.modeSet, { mode });
          renewTimer.current = setInterval(() => {
            rpcCall(RPC.modeRenew).catch(() => {});
          }, MODE_RENEW_MS);
        }
        setDetectionModeState(mode);
      } catch (e) {
        console.warn("[camera] mode switch failed", e);
      }
    },
    [clearRenew]
  );

  // Releasing manual control back to the presence machine when the box (or
  // the whole page) goes away — same cleanup frontend/src/screens/dev/
  // Camera.tsx does on unmount, so a closed dev tab doesn't leave the
  // camera stuck in a manual override forever.
  useEffect(() => clearRenew, [clearRenew]);
  useEffect(() => {
    if (!uiActive) {
      clearRenew();
      rpcCall(RPC.modeRelease).catch(() => {});
      setDetectionModeState("off");
    }
  }, [uiActive, clearRenew]);

  return { state, onMessage, uiActive, setUiActive, detectionMode, setDetectionMode };
}

export function CameraBox({
  state,
  uiActive,
  detectionMode,
  onSetDetectionMode,
}: {
  state: CameraState;
  uiActive: boolean;
  detectionMode: DetectionMode;
  onSetDetectionMode: (mode: DetectionMode) => void;
}) {
  const [streamKey, setStreamKey] = useState(0);
  const [failed, setFailed] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const streamUrl = `${resolveMirrorHttp()}/stream.mjpg`;

  // Reload the <img> whenever the camera goes from closed to open — a
  // stream URL loaded while the daemon had no camera open never recovers
  // on its own once the device comes up.
  useEffect(() => {
    if (state.camera_open) {
      setFailed(false);
      setRetryCount(0);
      setStreamKey((k) => k + 1);
    }
  }, [state.camera_open]);

  const handleError = () => {
    if (!state.camera_open) return; // daemon not streaming yet — expected
    if (retryCount < 3) {
      const delay = Math.min(1000 * Math.pow(2, retryCount), 4000);
      setTimeout(() => {
        setRetryCount((c) => c + 1);
        setStreamKey((k) => k + 1);
      }, delay);
    } else {
      setFailed(true);
    }
  };

  const showStream = uiActive && state.camera_open && !failed;

  return (
    <div>
      <div
        style={{
          position: "relative",
          width: "100%",
          aspectRatio: "4 / 3",
          borderRadius: 16,
          overflow: "hidden",
          background: "#0c0d0b",
          border: "1px solid #20211d",
        }}
      >
        {showStream ? (
          <img
            key={streamKey}
            src={`${streamUrl}?v=${streamKey}`}
            alt="camera"
            onError={handleError}
            onLoad={() => setRetryCount(0)}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        ) : (
          <div
            style={{
              width: "100%",
              height: "100%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexDirection: "column",
              gap: 8,
            }}
          >
            <span
              style={{
                fontFamily: "var(--mono)",
                fontSize: 11,
                letterSpacing: ".08em",
                textTransform: "uppercase",
                color: "rgba(233,232,221,.55)",
              }}
            >
              {!uiActive
                ? "offline"
                : !state.camera_open
                ? "camera daemon not running"
                : "stream error"}
            </span>
            {uiActive && failed && (
              <button
                onClick={() => {
                  setFailed(false);
                  setRetryCount(0);
                  setStreamKey((k) => k + 1);
                }}
                style={{
                  padding: "8px 16px",
                  borderRadius: 12,
                  border: "1px solid var(--line)",
                  background: "var(--paper-3)",
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  cursor: "pointer",
                }}
              >
                retry
              </button>
            )}
          </div>
        )}

        {uiActive && (
          <div
            style={{
              position: "absolute",
              top: 8,
              left: 8,
              display: "flex",
              gap: 6,
              flexWrap: "wrap",
            }}
          >
            <Badge label={state.mode} />
            {state.camera_open && <Badge label={`${state.fps.toFixed(1)} fps`} />}
            {state.detected_face && <Badge label={`face: ${state.detected_face}`} accent />}
            {state.finger_count != null && <Badge label={`fingers: ${state.finger_count}`} accent />}
          </div>
        )}
      </div>

      {uiActive && (
        <DetectionModeSwitch mode={detectionMode} onChange={onSetDetectionMode} />
      )}
    </div>
  );
}

function DetectionModeSwitch({
  mode,
  onChange,
}: {
  mode: DetectionMode;
  onChange: (mode: DetectionMode) => void;
}) {
  const options: { value: DetectionMode; label: string }[] = [
    { value: "face", label: "Face detect" },
    { value: "gesture", label: "Detekce gest" },
    { value: "off", label: "Vypnuto" },
  ];
  return (
    <div
      style={{
        display: "flex",
        border: "1px solid var(--line)",
        borderRadius: 999,
        overflow: "hidden",
        marginTop: 10,
      }}
    >
      {options.map((o) => {
        const selected = o.value === mode;
        return (
          <button
            key={o.value}
            onClick={() => onChange(o.value)}
            style={{
              flex: 1,
              border: "none",
              cursor: "pointer",
              fontFamily: "var(--mono)",
              fontSize: 11,
              padding: "8px 10px",
              background: selected ? "var(--ink)" : "transparent",
              color: selected ? "var(--paper)" : "var(--mute)",
              transition: ".15s",
            }}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

function Badge({ label, accent }: { label: string; accent?: boolean }) {
  return (
    <span
      style={{
        fontFamily: "var(--mono)",
        fontSize: 10,
        padding: "3px 7px",
        borderRadius: 999,
        background: accent ? "rgba(255,195,77,.85)" : "rgba(12,13,11,.7)",
        color: accent ? "#1a1a17" : "#cfcec2",
        border: accent ? "none" : "1px solid rgba(233,232,221,.2)",
      }}
    >
      {label}
    </span>
  );
}
