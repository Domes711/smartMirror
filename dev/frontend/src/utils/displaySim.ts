/**
 * JS port of the parts of backend/features/display/{service,driver,mqtt}.py
 * that matter for a browser-side stand-in: the monitor_config defaults, the
 * VCP power-mode ints ddcutil_getvcp() would actually return, and the
 * off_delay_s presence timer (GLOBAL_PRESENCE "present" wakes immediately,
 * "absent" only *schedules* standby — cancellable by a "present" before it
 * fires). Everything else (brightness/contrast/RGB/preset/mode/e2) is a
 * plain value with no hardware-specific logic worth porting — a real
 * monitor's ddcutil call either succeeds or doesn't; this always "succeeds".
 */

export interface DisplayState {
  brightness: number;
  contrast: number;
  red: number | null;
  green: number | null;
  blue: number | null;
  /** VCP D6 raw value: 1 = on, 4 = standby — same ints ddcutil_getvcp()
   * returns for VCP_POWER, not a plain "on"/"standby" string. */
  power: number;
  off_delay_s: number;
}

export const POWER_ON = 1;
export const POWER_STANDBY = 4;

export const OFF_DELAY_MIN_S = 30;
export const OFF_DELAY_MAX_S = 300;

export const DEFAULT_STATE: DisplayState = {
  brightness: 50,
  contrast: 75,
  red: 100,
  green: 100,
  blue: 100,
  power: POWER_ON,
  off_delay_s: OFF_DELAY_MIN_S,
};

const LS_KEY = "smartmirror-dev-display-state";

export function loadStoredState(): DisplayState {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return { ...DEFAULT_STATE };
    return { ...DEFAULT_STATE, ...JSON.parse(raw) };
  } catch {
    return { ...DEFAULT_STATE };
  }
}

export function storeState(state: DisplayState): void {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify(state));
  } catch {
    // private browsing / storage disabled — state just won't survive a reload
  }
}

export function clampPercent(n: number): number {
  return Math.max(0, Math.min(100, Math.round(n)));
}
