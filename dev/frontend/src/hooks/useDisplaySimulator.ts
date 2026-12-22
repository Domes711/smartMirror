import { useCallback, useEffect, useRef, useState } from "react";
import { publish } from "../utils/mqtt";
import {
  OFF_DELAY_MAX_S,
  OFF_DELAY_MIN_S,
  POWER_ON,
  POWER_STANDBY,
  clampPercent,
  loadStoredState,
  storeState,
  type DisplayState,
} from "../utils/displaySim";

const TOPIC = {
  state: "smartmirror/display/state",
  controlPrefix: "smartmirror/display/control/",
  globalPresence: "smartmirror/global/presence",
  profileChanged: "smartmirror/control/profile_changed",
} as const;

export interface DisplaySimState {
  active: boolean;
  state: DisplayState;
  /** ms left before the scheduled "absent -> standby" fires — null when no
   * standby is pending (presence is still "present", or already standby). */
  standbyRemainingMs: number | null;
}

/**
 * Runs the display daemon's presence-driven power logic in the browser —
 * see displaySim.ts for what's actually ported vs. a plain value. Publishes
 * the same retained smartmirror/display/state shape the real daemon would
 * (service.get_monitor_state()'s int VCP values, not "on"/"standby" strings).
 */
export function useDisplaySimulator() {
  const [active, setActiveState] = useState(true);
  const [state, setState] = useState<DisplayState>(() => loadStoredState());
  const stateRef = useRef(state);
  stateRef.current = state;
  const activeRef = useRef(active);
  activeRef.current = active;
  const offTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const standbyDeadlineRef = useRef<number | null>(null);
  const [standbyRemainingMs, setStandbyRemainingMs] = useState<number | null>(null);

  const publishState = useCallback((next: DisplayState) => {
    stateRef.current = next;
    storeState(next);
    setState(next);
    publish(TOPIC.state, next, true);
  }, []);

  const applyPatch = useCallback(
    (patch: Partial<DisplayState>) => {
      publishState({ ...stateRef.current, ...patch });
    },
    [publishState]
  );

  const clearOffTimer = useCallback(() => {
    if (offTimer.current) {
      clearTimeout(offTimer.current);
      offTimer.current = null;
    }
    standbyDeadlineRef.current = null;
    setStandbyRemainingMs(null);
  }, []);

  const onPresence = useCallback(
    (payload: string) => {
      clearOffTimer();
      if (payload === "present") {
        applyPatch({ power: POWER_ON });
        return;
      }
      if (payload === "absent") {
        const delayMs = stateRef.current.off_delay_s * 1000;
        standbyDeadlineRef.current = performance.now() + delayMs;
        offTimer.current = setTimeout(() => {
          standbyDeadlineRef.current = null;
          setStandbyRemainingMs(null);
          applyPatch({ power: POWER_STANDBY });
        }, delayMs);
      }
    },
    [applyPatch, clearOffTimer]
  );

  // Ticks the countdown display while a standby is pending — the timeout
  // itself (above) doesn't need this, it's purely for the dev UI.
  useEffect(() => {
    const id = setInterval(() => {
      if (standbyDeadlineRef.current === null) return;
      setStandbyRemainingMs(Math.max(0, standbyDeadlineRef.current - performance.now()));
    }, 250);
    return () => clearInterval(id);
  }, []);

  const onMessage = useCallback(
    (topic: string, payload: string) => {
      if (!activeRef.current) return;
      if (topic === TOPIC.globalPresence) {
        onPresence(payload.trim());
        return;
      }
      if (topic === TOPIC.profileChanged) {
        // Real daemon re-applies that profile's brightness_day — this
        // simulator has no per-profile DB, so there's nothing to resolve;
        // just republish current state so a listener still gets a fresh
        // retained STATE on a profile switch.
        publishState({ ...stateRef.current });
        return;
      }
      if (!topic.startsWith(TOPIC.controlPrefix)) return;
      const cmd = topic.slice(TOPIC.controlPrefix.length);
      const raw = payload.trim();
      switch (cmd) {
        case "power":
          applyPatch({ power: raw.toLowerCase() === "on" ? POWER_ON : POWER_STANDBY });
          break;
        case "brightness": {
          const v = parseInt(raw, 10);
          if (!Number.isNaN(v)) applyPatch({ brightness: clampPercent(v) });
          break;
        }
        case "contrast": {
          const v = parseInt(raw, 10);
          if (!Number.isNaN(v)) applyPatch({ contrast: clampPercent(v) });
          break;
        }
        case "rgb": {
          try {
            const rgb = JSON.parse(raw);
            const patch: Partial<DisplayState> = {};
            if ("r" in rgb) patch.red = Number(rgb.r);
            if ("g" in rgb) patch.green = Number(rgb.g);
            if ("b" in rgb) patch.blue = Number(rgb.b);
            applyPatch(patch);
          } catch {
            // malformed rgb payload — ignore
          }
          break;
        }
        case "off_delay": {
          const v = parseInt(raw, 10);
          if (!Number.isNaN(v) && v >= OFF_DELAY_MIN_S && v <= OFF_DELAY_MAX_S) {
            applyPatch({ off_delay_s: v });
          }
          break;
        }
        case "get_state":
          publishState({ ...stateRef.current });
          break;
        // preset/mode/e2: real daemon forwards these straight to ddcutil
        // with no readback field in STATE — nothing to reflect here.
        default:
          break;
      }
    },
    [applyPatch, onPresence, publishState]
  );

  // Publish retained state once on mount (daemon startup equivalent).
  useEffect(() => {
    publish(TOPIC.state, stateRef.current, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => clearOffTimer, [clearOffTimer]);

  const setActive = useCallback(
    (next: boolean) => {
      activeRef.current = next;
      setActiveState(next);
      if (!next) clearOffTimer();
    },
    [clearOffTimer]
  );

  return {
    state: { active, state, standbyRemainingMs } satisfies DisplaySimState,
    onMessage,
    setActive,
    setBrightness: (v: number) => applyPatch({ brightness: clampPercent(v) }),
    setContrast: (v: number) => applyPatch({ contrast: clampPercent(v) }),
    setRgb: (rgb: Partial<{ red: number; green: number; blue: number }>) => applyPatch(rgb),
    setPower: (power: number) => applyPatch({ power }),
    setOffDelay: (v: number) => applyPatch({ off_delay_s: v }),
  };
}
