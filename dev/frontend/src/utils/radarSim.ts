/**
 * JS port of backend/features/radar/daemon.py's processing pipeline
 * (apply_axis -> clean_targets -> drop_excluded -> TargetSmoother ->
 * PresenceTracker) plus RadarState.handle()'s CONTROL command set. Mirrors
 * that file closely enough to diff against it; keep the two in sync if the
 * real daemon's pipeline changes.
 *
 * Config persistence: the real daemon reads/writes backend/features/radar/
 * config.py, which goes through SQLite (data/device_config.py) — a browser
 * can't touch that file. So this simulator keeps config in memory and
 * mirrors it to localStorage (not the DB) purely so a page reload doesn't
 * reset calibration back to defaults mid-session.
 */

export interface Target {
  x: number; // mm
  y: number; // mm
  speed: number;
}

export interface RadarConfig {
  zone: { x: number; y: number };
  x_offset: number;
  invert_x: boolean;
  enter_frames: number;
  max_range_mm: number;
  min_speed: number;
  alpha: number;
  deadband_mm: number;
  exclusions: [number, number][];
}

export const DEFAULT_CONFIG: RadarConfig = {
  zone: { x: 400, y: 1500 },
  x_offset: 0,
  invert_x: false,
  enter_frames: 3,
  max_range_mm: 6000,
  min_speed: 0,
  alpha: 0.3,
  deadband_mm: 60,
  exclusions: [],
};

const CONFIG_KEYS = Object.keys(DEFAULT_CONFIG) as (keyof RadarConfig)[];

const LS_KEY = "smartmirror-dev-radar-config";

export function loadStoredConfig(): RadarConfig {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return { ...DEFAULT_CONFIG };
    const parsed = JSON.parse(raw);
    return { ...DEFAULT_CONFIG, ...parsed };
  } catch {
    return { ...DEFAULT_CONFIG };
  }
}

export function storeConfig(cfg: RadarConfig): void {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify(cfg));
  } catch {
    // private browsing / storage disabled — config just won't survive a reload
  }
}

export function applyAxis(targets: Target[], xOffset: number, invertX: boolean): Target[] {
  return targets.map((t) => ({
    x: (invertX ? -t.x : t.x) - xOffset,
    y: t.y,
    speed: t.speed,
  }));
}

export function cleanTargets(targets: Target[], maxRangeMm: number, minSpeed: number): Target[] {
  return targets.filter((t) => {
    if (t.x === 0 && t.y === 0) return false;
    if (t.y <= 0 || t.y > maxRangeMm) return false;
    if (minSpeed && t.speed < minSpeed) return false;
    return true;
  });
}

const EXCL_RADIUS_MM = 250;
const BASELINE_GRID_MM = 150;

export function dropExcluded(targets: Target[], exclusions: [number, number][]): Target[] {
  if (exclusions.length === 0) return targets;
  return targets.filter(
    (t) => !exclusions.some(([ex, ey]) => Math.hypot(t.x - ex, t.y - ey) <= EXCL_RADIUS_MM)
  );
}

export function buildExclusions(points: [number, number][]): [number, number][] {
  const seen = new Set<string>();
  const out: [number, number][] = [];
  for (const [x, y] of points) {
    const cx = Math.round(x / BASELINE_GRID_MM) * BASELINE_GRID_MM;
    const cy = Math.round(y / BASELINE_GRID_MM) * BASELINE_GRID_MM;
    const key = `${cx},${cy}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push([cx, cy]);
    }
  }
  return out;
}

const SMOOTH_GATE_MM = 600;
const SMOOTH_MAX_MISSES = 5;

interface Track {
  x: number;
  y: number;
  speed: number;
  misses: number;
}

/** Port of TargetSmoother. */
export class TargetSmoother {
  alpha: number;
  deadbandMm: number;
  private tracks: Track[] = [];

  constructor(alpha: number, deadbandMm: number) {
    this.alpha = alpha;
    this.deadbandMm = deadbandMm;
  }

  update(targets: Target[]): Target[] {
    const matched = new Set<number>();
    const newTracks: Track[] = [];

    for (const t of targets) {
      let bestI: number | null = null;
      let bestD = Infinity;
      this.tracks.forEach((tr, i) => {
        if (matched.has(i)) return;
        const d = Math.hypot(t.x - tr.x, t.y - tr.y);
        if (d <= SMOOTH_GATE_MM && d < bestD) {
          bestI = i;
          bestD = d;
        }
      });
      if (bestI === null) {
        newTracks.push({ x: t.x, y: t.y, speed: t.speed, misses: 0 });
      } else {
        const tr = this.tracks[bestI];
        const dx = t.x - tr.x;
        const dy = t.y - tr.y;
        if (Math.hypot(dx, dy) > this.deadbandMm) {
          tr.x += this.alpha * dx;
          tr.y += this.alpha * dy;
        }
        tr.speed = t.speed;
        tr.misses = 0;
        matched.add(bestI);
      }
    }

    this.tracks.forEach((tr, i) => {
      if (!matched.has(i)) tr.misses += 1;
    });
    this.tracks = this.tracks.filter((tr) => tr.misses <= SMOOTH_MAX_MISSES).concat(newTracks);

    return this.tracks.map((tr) => ({
      x: Math.round(tr.x),
      y: Math.round(tr.y),
      speed: tr.speed,
    }));
  }
}

export type PresenceEvent = "PRESENT" | "ABSENT" | null;

export const ABSENCE_TIMEOUT_MS = 60_000;

/** Port of PresenceTracker. */
export class PresenceTracker {
  xMm: number;
  yMm: number;
  enterConsecutive: number;
  private present = false;
  private lastSeen: number | null = null;
  private streak = 0;
  private lastInRange = false;

  constructor(xMm: number, yMm: number, enterConsecutive: number) {
    this.xMm = xMm;
    this.yMm = yMm;
    this.enterConsecutive = Math.max(1, enterConsecutive);
  }

  get isPresent(): boolean {
    return this.present;
  }

  /** ms left before ABSENCE_TIMEOUT_MS fires, or null if not counting down
   * (not present, or the last update() still had a target in range) — for
   * the dev UI's countdown display, not used by the pipeline itself. */
  absenceRemainingMs(nowMs: number): number | null {
    if (!this.present || this.lastInRange || this.lastSeen === null) return null;
    return Math.max(0, ABSENCE_TIMEOUT_MS - (nowMs - this.lastSeen));
  }

  update(targets: Target[], nowMs: number): PresenceEvent {
    const inRange = targets.some(
      (t) => Math.abs(t.x) <= this.xMm && t.y > 0 && t.y <= this.yMm
    );
    this.lastInRange = inRange;

    if (inRange) {
      this.lastSeen = nowMs;
      this.streak += 1;
      if (!this.present && this.streak >= this.enterConsecutive) {
        this.present = true;
        return "PRESENT";
      }
      return null;
    }

    this.streak = 0;
    if (this.present) {
      const elapsed = this.lastSeen !== null ? nowMs - this.lastSeen : ABSENCE_TIMEOUT_MS;
      if (elapsed >= ABSENCE_TIMEOUT_MS) {
        this.present = false;
        this.lastSeen = null;
        return "ABSENT";
      }
    }
    return null;
  }
}

/** Port of RadarState — holds config + in-flight baseline job, answers
 * CONTROL commands exactly like daemon.py's state.handle(). */
export class RadarState {
  config: RadarConfig;
  lastTargets: Target[] = [];
  private baselineDeadline: number | null = null;
  private baselinePoints: [number, number][] = [];
  dirty = true; // publish config once at startup, same as the real daemon

  constructor(config: RadarConfig) {
    this.config = config;
  }

  feedBaseline(targets: Target[], nowMs: number): void {
    if (this.baselineDeadline === null) return;
    for (const t of targets) this.baselinePoints.push([t.x, t.y]);
    if (nowMs >= this.baselineDeadline) {
      this.config = { ...this.config, exclusions: buildExclusions(this.baselinePoints) };
      this.baselineDeadline = null;
      this.baselinePoints = [];
      this.dirty = true;
    }
  }

  private nearestCenter(targets: Target[]): Target | null {
    let best: Target | null = null;
    for (const t of targets) {
      if (best === null || Math.abs(t.x) < Math.abs(best.x)) best = t;
    }
    return best;
  }

  /** cmd: "set_config" | "get_config" | "set_center" | "set_axis" | "baseline" | "reset" */
  handle(payload: Record<string, unknown>, nowMs: number): void {
    const cmd = payload?.cmd;
    const cfg = { ...this.config };
    if (cmd === "get_config") {
      // just re-publish (dirty below)
    } else if (cmd === "set_config") {
      const next = (payload.config as Partial<RadarConfig>) ?? {};
      for (const k of CONFIG_KEYS) {
        if (k in next) (cfg as any)[k] = (next as any)[k];
      }
    } else if (cmd === "set_center") {
      const tgt = this.nearestCenter(this.lastTargets);
      if (tgt) cfg.x_offset = (cfg.x_offset ?? 0) + tgt.x;
    } else if (cmd === "set_axis") {
      const tgt = this.nearestCenter(this.lastTargets);
      if (tgt && tgt.x < 0) cfg.invert_x = !cfg.invert_x;
    } else if (cmd === "baseline") {
      this.baselineDeadline = nowMs + Number(payload.seconds ?? 10) * 1000;
      this.baselinePoints = [];
      cfg.exclusions = [];
    } else if (cmd === "reset") {
      Object.assign(cfg, DEFAULT_CONFIG);
    } else {
      return;
    }
    this.config = cfg;
    this.dirty = true;
  }
}
