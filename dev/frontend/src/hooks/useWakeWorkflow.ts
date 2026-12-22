import { useCallback, useEffect, useRef, useState } from "react";

// backend/features/camera/mode_controller.py's FACE_WINDOW_S — hardcoded on
// the backend (not read from any MQTT config), duplicated here only for the
// dev UI's countdown display.
const FACE_WINDOW_MS = 5.0 * 1000;

/**
 * Tracks the real wake-up + face-recognition flow purely by observing MQTT
 * traffic already on the bus — no simulation of its own, just a read-only
 * projection of backend/features/{radar,distance,presence,camera}/ and
 * MagicMirror/js/profile.js's actual behavior:
 *
 *   radar presence --\
 *                      AND (features/presence/combiner.py) --> global presence
 *   distance presence-/                                            |
 *                                                                   v
 *                                        display wakes (features/display)
 *                                        core enters "scanning" (profile.js) *
 *                                        camera enters "face" mode (mode_controller.py)
 *                                                                   |
 *                                       +---------------------------+---------------------------+
 *                                       |                                                         |
 *                              face recognized (FACE_EVERY-frame match)          no match within FACE_WINDOW_S (5s)
 *                              -> camera/recognition {user}                      -> camera mode "gesture"
 *                              -> core state "user"                             -> core shows "unknown" (user_unknown)
 *
 * * The core's scanning state has no MQTT signal of its own (profile.js
 *   only emits PROFILE_STATE over socket.io, which this page can't see) —
 *   step 5 is INFERRED: active from global presence=present until the
 *   first recognition result or a mode switch away from "face".
 */

export type WakeStepId =
  | "radarPresence"
  | "distancePresence"
  | "globalPresence"
  | "displayOn"
  | "coreScanning"
  | "cameraFace"
  | "recognized"
  | "gesture";

export interface WakeWorkflowState {
  active: Record<WakeStepId, boolean>;
  recognizedUser: string | null;
  /** ms left in the camera's 5s face-detection window before it gives up
   * and moves to gesture mode — null while not in face mode. */
  faceWindowRemainingMs: number | null;
}

const EMPTY_ACTIVE: Record<WakeStepId, boolean> = {
  radarPresence: false,
  distancePresence: false,
  globalPresence: false,
  displayOn: false,
  coreScanning: false,
  cameraFace: false,
  recognized: false,
  gesture: false,
};

export function useWakeWorkflow() {
  const [state, setState] = useState<WakeWorkflowState>({
    active: { ...EMPTY_ACTIVE },
    recognizedUser: null,
    faceWindowRemainingMs: null,
  });
  const stateRef = useRef(state);
  stateRef.current = state;
  const faceWindowDeadlineRef = useRef<number | null>(null);

  const patch = useCallback((patch: Partial<Record<WakeStepId, boolean>>, recognizedUser?: string | null) => {
    const next: WakeWorkflowState = {
      ...stateRef.current,
      active: { ...stateRef.current.active, ...patch },
      recognizedUser: recognizedUser !== undefined ? recognizedUser : stateRef.current.recognizedUser,
    };
    stateRef.current = next;
    setState(next);
  }, []);

  const setFaceWindowRemainingMs = useCallback((ms: number | null) => {
    const next = { ...stateRef.current, faceWindowRemainingMs: ms };
    stateRef.current = next;
    setState(next);
  }, []);

  // Ticks the face-detection-window countdown while the camera is in face
  // mode — purely for the dev UI, the backend's own 5s timer is independent.
  useEffect(() => {
    const id = setInterval(() => {
      if (faceWindowDeadlineRef.current === null) return;
      setFaceWindowRemainingMs(Math.max(0, faceWindowDeadlineRef.current - performance.now()));
    }, 250);
    return () => clearInterval(id);
  }, [setFaceWindowRemainingMs]);

  const onMessage = useCallback(
    (topic: string, payload: string) => {
      if (topic === "smartmirror/radar/presence") {
        patch({ radarPresence: payload.trim() === "present" });
        return;
      }
      if (topic === "smartmirror/distance/presence") {
        patch({ distancePresence: payload.trim() === "present" });
        return;
      }
      if (topic === "smartmirror/global/presence") {
        const present = payload.trim() === "present";
        faceWindowDeadlineRef.current = null;
        setFaceWindowRemainingMs(null);
        if (present) {
          // A fresh wake cycle starts: scanning begins, any previous
          // recognized/gesture result from the last visit is stale.
          patch({ globalPresence: true, coreScanning: true, cameraFace: false, recognized: false, gesture: false }, null);
        } else {
          patch({ globalPresence: false, coreScanning: false, cameraFace: false, recognized: false, gesture: false }, null);
        }
        return;
      }
      if (topic === "smartmirror/display/state") {
        try {
          const data = JSON.parse(payload);
          patch({ displayOn: data.power === 1 || data.power === "on" });
        } catch {
          // ignore malformed state payload
        }
        return;
      }
      if (topic === "smartmirror/camera/state") {
        try {
          const data = JSON.parse(payload);
          if (data.mode === "face") {
            // Start the 5s countdown only on the transition INTO face mode
            // — the backend re-publishes STATE on every health change
            // while still in face mode (fps ticks, etc.), which must not
            // restart the window each time.
            if (!stateRef.current.active.cameraFace) {
              faceWindowDeadlineRef.current = performance.now() + FACE_WINDOW_MS;
            }
            patch({ cameraFace: true, gesture: false });
          } else if (data.mode === "gesture") {
            // The 5s face window elapsed with no match — core shows
            // "unknown", camera moves to gesture detection.
            faceWindowDeadlineRef.current = null;
            setFaceWindowRemainingMs(null);
            patch({ cameraFace: false, coreScanning: false, gesture: true });
          } else if (data.mode === "idle") {
            // Either nobody's there any more, or a match just ended the
            // session (mode_controller.py: matched face -> idle).
            faceWindowDeadlineRef.current = null;
            setFaceWindowRemainingMs(null);
            patch({ cameraFace: false, coreScanning: false });
          }
        } catch {
          // ignore malformed state payload
        }
        return;
      }
      if (topic === "smartmirror/camera/recognition") {
        try {
          const data = JSON.parse(payload);
          if (data.user) {
            faceWindowDeadlineRef.current = null;
            setFaceWindowRemainingMs(null);
            patch({ coreScanning: false, cameraFace: false, recognized: true }, data.user);
          }
        } catch {
          // ignore malformed recognition payload
        }
      }
    },
    [patch, setFaceWindowRemainingMs]
  );

  return { state, onMessage };
}
