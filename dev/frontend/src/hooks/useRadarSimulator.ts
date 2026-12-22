import { useCallback, useEffect, useRef, useState } from "react";
import { publish } from "../utils/mqtt";
import { handleRpc } from "../utils/mqttRpcServer";
import {
  applyAxis,
  cleanTargets,
  dropExcluded,
  loadStoredConfig,
  PresenceTracker,
  RadarState,
  storeConfig,
  TargetSmoother,
  type RadarConfig,
  type Target,
} from "../utils/radarSim";

const TOPIC = {
  presence: "smartmirror/radar/presence",
  targets: "smartmirror/radar/targets",
  control: "smartmirror/radar/control",
  config: "smartmirror/radar/config",
  status: "smartmirror/radar/status",
  rpcServiceGet: "smartmirror/radar/rpc/service/get",
  rpcServiceSet: "smartmirror/radar/rpc/service/set",
} as const;

const TICK_MS = 100; // ~10 Hz, same as the real daemon's TARGET_PUB_INTERVAL
const STREAM_TIMEOUT_MS = 15_000; // same as daemon.py's STREAM_TIMEOUT_S

export interface RadarSimState {
  active: boolean;
  config: RadarConfig;
  /** The person placed on the map, in raw (pre-axis-correction) radar mm —
   * null means nobody is standing in front of the sensor. */
  personRaw: { x: number; y: number } | null;
  /** Smoothed, axis-corrected target the pipeline actually produced (what a
   * real LD2450 track would look like) — for drawing the live dot. */
  smoothedTarget: Target | null;
  present: boolean;
  /** ms left before the real daemon's 60s ABSENCE_TIMEOUT_SEC would flip
   * this to absent — null while a target is in range or already absent.
   * See radarSim.ts's PresenceTracker.absenceRemainingMs(). */
  absenceRemainingMs: number | null;
}

/**
 * Runs the radar daemon's full pipeline in the browser, fed by a single
 * simulated point (set via the map) instead of UART frames. See
 * dev/frontend/src/radarSim.ts for the ported math.
 */
export function useRadarSimulator() {
  const [active, setActiveState] = useState(true);
  const [config, setConfigState] = useState<RadarConfig>(() => loadStoredConfig());
  const [personRaw, setPersonRaw] = useState<{ x: number; y: number } | null>(null);
  const [smoothedTarget, setSmoothedTarget] = useState<Target | null>(null);
  const [present, setPresent] = useState(false);
  const [absenceRemainingMs, setAbsenceRemainingMs] = useState<number | null>(null);

  const stateRef = useRef<RadarState>(new RadarState(loadStoredConfig()));
  const smootherRef = useRef(new TargetSmoother(config.alpha, config.deadband_mm));
  const trackerRef = useRef(
    new PresenceTracker(config.zone.x, config.zone.y, config.enter_frames)
  );
  const streamDeadlineRef = useRef<number | null>(null);
  const personRawRef = useRef(personRaw);
  personRawRef.current = personRaw;
  const activeRef = useRef(active);
  activeRef.current = active;

  const publishConfig = useCallback(() => {
    publish(TOPIC.config, stateRef.current.config, true);
  }, []);

  const publishStatus = useCallback((isActive: boolean) => {
    publish(TOPIC.status, { active: isActive, available: true }, true);
  }, []);

  const applyConfigToWorkers = useCallback(() => {
    const cfg = stateRef.current.config;
    smootherRef.current.alpha = cfg.alpha;
    smootherRef.current.deadbandMm = cfg.deadband_mm;
    trackerRef.current.xMm = cfg.zone.x;
    trackerRef.current.yMm = cfg.zone.y;
    trackerRef.current.enterConsecutive = Math.max(1, cfg.enter_frames);
  }, []);

  // ---- CONTROL + RPC handling, wired through the app's shared onMessage
  // dispatcher (see App.tsx) rather than a second mqtt.js subscription. ----
  const onMessage = useCallback(
    (topic: string, payload: string) => {
      if (
        handleRpc(topic, payload, TOPIC.rpcServiceGet, () => ({
          active: activeRef.current,
          available: true,
        }))
      ) {
        return;
      }
      if (
        handleRpc(topic, payload, TOPIC.rpcServiceSet, (req) => {
          const next = !!req.active;
          setActiveState(next);
          publishStatus(next);
          return { active: next, available: true };
        })
      ) {
        return;
      }
      if (topic !== TOPIC.control) return;
      let req: Record<string, unknown>;
      try {
        req = JSON.parse(payload);
      } catch {
        return;
      }
      const now = performance.now();
      if (req.cmd === "stream") {
        streamDeadlineRef.current = req.active === false ? null : now + STREAM_TIMEOUT_MS;
        return;
      }
      stateRef.current.handle(req, now);
    },
    [publishStatus]
  );

  // Config persistence + republish whenever the daemon-equivalent state
  // marks itself dirty (mirrors daemon.py's `state.consume_dirty()` check).
  const flushIfDirty = useCallback(() => {
    if (!stateRef.current.dirty) return;
    stateRef.current.dirty = false;
    applyConfigToWorkers();
    storeConfig(stateRef.current.config);
    setConfigState({ ...stateRef.current.config });
    publishConfig();
  }, [applyConfigToWorkers, publishConfig]);

  // Publish STATUS + CONFIG once on mount (daemon startup equivalent).
  useEffect(() => {
    publishStatus(active);
    applyConfigToWorkers();
    publishConfig();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Tick loop — only runs the pipeline while "online"; an offline radar
  // can't report targets or presence either.
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => {
      const now = performance.now();
      const cfg = stateRef.current.config;

      const raw: Target[] = personRawRef.current
        ? [{ x: personRawRef.current.x, y: personRawRef.current.y, speed: 0 }]
        : [];

      const corrected = applyAxis(raw, cfg.x_offset, cfg.invert_x);
      const cleaned = cleanTargets(corrected, cfg.max_range_mm, cfg.min_speed);
      stateRef.current.feedBaseline(cleaned, now);
      const filtered = dropExcluded(cleaned, cfg.exclusions);
      const targets = smootherRef.current.update(filtered);
      stateRef.current.lastTargets = targets;

      const event = trackerRef.current.update(targets, now);

      setSmoothedTarget(targets[0] ?? null);
      setAbsenceRemainingMs(trackerRef.current.absenceRemainingMs(now));

      if (
        streamDeadlineRef.current !== null &&
        now < streamDeadlineRef.current
      ) {
        publish(
          TOPIC.targets,
          { targets: targets.map((t) => [t.x, t.y, t.speed]), present: trackerRef.current.isPresent, zone: cfg.zone },
          false
        );
      }

      flushIfDirty();

      if (event === "PRESENT") {
        setPresent(true);
        publish(TOPIC.presence, "present");
      } else if (event === "ABSENT") {
        setPresent(false);
        publish(TOPIC.presence, "absent");
      }
    }, TICK_MS);
    return () => clearInterval(id);
  }, [active, flushIfDirty]);

  const setActive = useCallback(
    (next: boolean) => {
      setActiveState(next);
      publishStatus(next);
      if (!next) {
        setSmoothedTarget(null);
        setAbsenceRemainingMs(null);
        if (present) {
          setPresent(false);
          publish(TOPIC.presence, "absent");
        }
      }
    },
    [present, publishStatus]
  );

  const setPerson = useCallback((pos: { x: number; y: number } | null) => {
    setPersonRaw(pos);
  }, []);

  return {
    state: { active, config, personRaw, smoothedTarget, present, absenceRemainingMs } satisfies RadarSimState,
    onMessage,
    setActive,
    setPerson,
  };
}
