/**
 * JS port of backend/features/distance/daemon.py's pipeline (clean_reading
 * -> average_reading -> PresenceTracker) plus its config RPC
 * (RPC_CONFIG_GET/SET, same request/reply shape as radarSim.ts's RPC
 * handling). Keep in sync with daemon.py if that pipeline changes.
 *
 * Config persistence: same approach as radarSim.ts — the real daemon reads/
 * writes backend/features/distance/config.py through SQLite, which a
 * browser can't touch, so this simulator keeps config in memory and mirrors
 * it to localStorage just so a reload doesn't reset calibration.
 */

export interface DistanceConfig {
  warn_cm: number;
  max_range_cm: number;
  avg_window_ms: number;
  absent_after_n: number;
}

export const DEFAULT_CONFIG: DistanceConfig = {
  warn_cm: 30,
  max_range_cm: 400,
  avg_window_ms: 1000,
  absent_after_n: 3,
};

const LS_KEY = "smartmirror-dev-distance-config";

export function loadStoredConfig(): DistanceConfig {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return { ...DEFAULT_CONFIG };
    return { ...DEFAULT_CONFIG, ...JSON.parse(raw) };
  } catch {
    return { ...DEFAULT_CONFIG };
  }
}

export function storeConfig(cfg: DistanceConfig): void {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify(cfg));
  } catch {
    // private browsing / storage disabled — config just won't survive a reload
  }
}

/** Port of clean_reading: drop a failed echo (<=0) or anything past range. */
export function cleanReading(cm: number | null, maxRangeCm: number): number | null {
  if (cm === null || cm <= 0 || cm > maxRangeCm) return null;
  return Math.round(cm * 10) / 10;
}

/** Port of average_reading: mean of the valid samples in one window, null
 * if every sample was a dropped/missing echo. */
export function averageReading(samples: (number | null)[]): number | null {
  const valid = samples.filter((s): s is number => s !== null);
  if (valid.length === 0) return null;
  const mean = valid.reduce((a, b) => a + b, 0) / valid.length;
  return Math.round(mean * 10) / 10;
}

export type PresenceEvent = "PRESENT" | "ABSENT" | null;

/** Port of PresenceTracker — PRESENT fires immediately on a near reading
 * (no entry debounce); ABSENT only after absent_after_n consecutive
 * above-threshold (or missing) readings in a row. */
export class PresenceTracker {
  warnCm: number;
  absentAfterN: number;
  private present = false;
  private farStreak = 0;

  constructor(warnCm: number, absentAfterN: number) {
    this.warnCm = warnCm;
    this.absentAfterN = Math.max(1, absentAfterN);
  }

  get isPresent(): boolean {
    return this.present;
  }

  /** Windows still needed (each one window_ms long) before the real
   * daemon's absent_after_n consecutive above-threshold readings would
   * flip this to absent — 0 while a near reading just arrived. For the
   * dev UI's countdown display, not used by the pipeline itself. */
  get windowsUntilAbsent(): number {
    if (!this.present) return 0;
    return Math.max(0, this.absentAfterN - this.farStreak);
  }

  update(cm: number | null): PresenceEvent {
    const near = cm !== null && cm <= this.warnCm;

    if (near) {
      this.farStreak = 0;
      if (!this.present) {
        this.present = true;
        return "PRESENT";
      }
      return null;
    }

    this.farStreak += 1;
    if (this.present && this.farStreak >= this.absentAfterN) {
      this.present = false;
      return "ABSENT";
    }
    return null;
  }
}
