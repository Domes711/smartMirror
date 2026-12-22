import { useCallback, useEffect, useRef, useState } from "react";
import { publish } from "../utils/mqtt";
import { handleRpc } from "../utils/mqttRpcServer";
import {
  averageReading,
  cleanReading,
  loadStoredConfig,
  PresenceTracker,
  storeConfig,
  type DistanceConfig,
} from "../utils/distanceSim";

const TOPIC = {
  status: "smartmirror/distance/status",
  config: "smartmirror/distance/config",
  control: "smartmirror/distance/control",
  // This sensor's own verdict — NOT the combined signal any more. See
  // backend/features/presence/combiner.py: the real smartmirror/global/
  // presence is published only by that feature once radar AND distance
  // both say "present".
  presence: "smartmirror/distance/presence",
  rpcConfigGet: "smartmirror/distance/rpc/config/get",
  rpcConfigSet: "smartmirror/distance/rpc/config/set",
  rpcConfigGetReply: "smartmirror/distance/rpc/config/get/_hw-sim-reply",
} as const;

const SAMPLE_INTERVAL_MS = 200; // same as daemon.py's SAMPLE_INTERVAL_S (~5 Hz)

export interface DistanceSimState {
  active: boolean;
  config: DistanceConfig;
  /** The distance (cm) the map's click/drag currently simulates — null
   * means nobody is standing in front of the sensor (no echo). */
  personCm: number | null;
  present: boolean;
  /** ms left before the real daemon's absent_after_n consecutive
   * above-threshold readings would flip this to absent — null while a
   * near reading just arrived or already absent. Derived from
   * PresenceTracker.windowsUntilAbsent * avg_window_ms. */
  absenceRemainingMs: number | null;
}

/**
 * Runs the distance daemon's presence pipeline (clean_reading ->
 * average_reading -> PresenceTracker) in the browser, fed by a single
 * simulated distance instead of GPIO echo timings — see
 * dev/frontend/src/distanceSim.ts.
 *
 * Unlike the real daemon, this does NOT publish the averaged reading on
 * `smartmirror/distance/reading` — only the resulting present/absent
 * transition on this sensor's own `smartmirror/distance/presence` topic
 * (features/presence/ combines it with radar's into the real
 * `smartmirror/global/presence`). The real sensor's continuous ~5Hz READING
 * stream exists for the dev console's live cm display; this simulator has
 * no such console to feed, so there is no reason to keep publishing
 * distance readings onto a shared dev broker.
 * Calibration (warn_cm, max_range_cm, …) comes from the real MQTT config —
 * the retained CONFIG topic the real backend now also pushes on startup
 * (backend/features/distance/mqtt.py's publish_config()) — with an RPC
 * get as a fallback for a daemon that hasn't republished yet, and
 * localStorage only as what survives a page reload before either answers.
 */
export function useDistanceSimulator() {
  const [active, setActiveState] = useState(true);
  const [config, setConfigState] = useState<DistanceConfig>(() => loadStoredConfig());
  const [personCm, setPersonCmState] = useState<number | null>(null);
  const [present, setPresent] = useState(false);
  const [absenceRemainingMs, setAbsenceRemainingMs] = useState<number | null>(null);

  const configRef = useRef(config);
  configRef.current = config;
  const personCmRef = useRef(personCm);
  personCmRef.current = personCm;
  const activeRef = useRef(active);
  activeRef.current = active;
  const trackerRef = useRef(new PresenceTracker(config.warn_cm, config.absent_after_n));
  const samplesRef = useRef<(number | null)[]>([]);
  const windowDeadlineRef = useRef(0);

  const publishStatus = useCallback((isActive: boolean) => {
    publish(TOPIC.status, { active: isActive, available: isActive }, true);
  }, []);

  const applyConfig = useCallback((cfg: DistanceConfig) => {
    configRef.current = cfg;
    trackerRef.current.warnCm = cfg.warn_cm;
    trackerRef.current.absentAfterN = Math.max(1, cfg.absent_after_n);
    storeConfig(cfg);
    setConfigState(cfg);
  }, []);

  // Ask for the real config once on mount — covers a daemon that was
  // already running before this tab opened (its retained CONFIG push
  // happened at ITS startup, which may predate ours). The reply comes back
  // through the normal onMessage dispatcher below, not a one-off promise.
  const requestConfig = useCallback(() => {
    publish(TOPIC.rpcConfigGet, {
      _rid: Math.random().toString(16).slice(2),
      _reply: TOPIC.rpcConfigGetReply,
    });
  }, []);

  const onMessage = useCallback(
    (topic: string, payload: string) => {
      // Real backend's retained config push — the primary source of truth.
      if (topic === TOPIC.config) {
        try {
          const data = JSON.parse(payload);
          applyConfig({ ...configRef.current, ...data });
        } catch {
          // ignore malformed config payload
        }
        return;
      }
      // Our own RPC get's reply (envelope: {_rid, ok, ...config}) — the
      // one-shot fallback for a daemon whose retained CONFIG push predates
      // this tab's subscription.
      if (topic === TOPIC.rpcConfigGetReply) {
        try {
          const { ok: _ok, _rid: _rid2, ...data } = JSON.parse(payload);
          applyConfig({ ...configRef.current, ...data });
        } catch {
          // ignore malformed reply
        }
        return;
      }
      if (
        handleRpc(topic, payload, TOPIC.rpcConfigGet, () => ({ ...configRef.current }))
      ) {
        return;
      }
      if (
        handleRpc(topic, payload, TOPIC.rpcConfigSet, (req) => {
          const next = { ...configRef.current };
          for (const k of Object.keys(configRef.current) as (keyof DistanceConfig)[]) {
            if (k in req) (next as any)[k] = req[k];
          }
          applyConfig(next);
          return { ...next };
        })
      ) {
        return;
      }
      if (topic !== TOPIC.control) return;
      try {
        const data = JSON.parse(payload);
        if (typeof data.active === "boolean") {
          activeRef.current = data.active;
          setActiveState(data.active);
        }
      } catch {
        // non-JSON control payload — ignore
      }
    },
    [applyConfig]
  );

  // Publish STATUS once on mount (daemon startup equivalent) and ask the
  // real backend for its current calibration.
  useEffect(() => {
    publishStatus(active);
    requestConfig();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Sample loop: collect readings for avg_window_ms, average them, and feed
  // the presence tracker — mirrors daemon.py's main loop timing exactly,
  // but the averaged value itself never leaves the browser (see module
  // docstring above for why).
  useEffect(() => {
    windowDeadlineRef.current = performance.now() + configRef.current.avg_window_ms;
    const id = setInterval(() => {
      if (!activeRef.current) return;
      const cfg = configRef.current;

      const raw = personCmRef.current;
      const cm = cleanReading(raw, cfg.max_range_cm);
      samplesRef.current.push(cm);

      const now = performance.now();
      if (now < windowDeadlineRef.current) return;

      const windowMs = Math.max(cfg.avg_window_ms, SAMPLE_INTERVAL_MS);
      windowDeadlineRef.current = now + windowMs;

      const avg = averageReading(samplesRef.current);
      samplesRef.current = [];

      const event = trackerRef.current.update(avg);
      setAbsenceRemainingMs(
        trackerRef.current.isPresent
          ? trackerRef.current.windowsUntilAbsent * windowMs
          : null
      );
      if (event === "PRESENT") {
        setPresent(true);
        publish(TOPIC.presence, "present");
      } else if (event === "ABSENT") {
        setPresent(false);
        publish(TOPIC.presence, "absent");
      }
    }, SAMPLE_INTERVAL_MS);
    return () => clearInterval(id);
  }, []);

  const setActive = useCallback(
    (next: boolean) => {
      activeRef.current = next;
      setActiveState(next);
      publishStatus(next);
      if (!next) {
        samplesRef.current = [];
        setAbsenceRemainingMs(null);
        if (present) {
          setPresent(false);
          publish(TOPIC.presence, "absent");
        }
      }
    },
    [present, publishStatus]
  );

  const setPersonCm = useCallback((cm: number | null) => {
    setPersonCmState(cm);
  }, []);

  return {
    state: { active, config, personCm, present, absenceRemainingMs } satisfies DistanceSimState,
    onMessage,
    setActive,
    setPersonCm,
  };
}
