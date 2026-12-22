import { useAppDispatch, useAppSelector } from "@/app/hooks";
import { useT } from "@/i18n/useT";
import { BottomSheet, Segmented, tokens as C, h2, eyebrow } from "@/components/ui";
import { devActions } from "@/features/dev/devSlice";
import { TOPICS, isConnected, resolveMqttUrl } from "@/services/mqtt";
import * as fx from "@/app/thunks";
import { useGetCameraProfilesQuery } from "@/app/api/cameraApi";
import { useEffect, useState } from "react";
import { MessageLogDetail } from "./MessageLog";

export default function Comms() {
  const dispatch = useAppDispatch();
  const { L, en } = useT();
  const sent = useAppSelector((s) => s.dev.sentMsgs);
  const name = useAppSelector((s) => s.dev.commsName);
  const panel = useAppSelector((s) => s.dev.commsPanel);
  const connected = isConnected();
  const { data: allProfiles } = useGetCameraProfilesQuery();
  const profiles = (allProfiles ?? []).filter((p) => !p.is_default);
  const [selectedTarget, setSelectedTarget] = useState<"user" | "monitor">("user");
  const [logOpen, setLogOpen] = useState(false);

  // Default the comms target to the first non-default profile, once loaded.
  useEffect(() => {
    if (profiles.length > 0 && !name) dispatch(devActions.setCommsName(profiles[0].name));
  }, [dispatch, name, profiles]);

  // User mode presets: radar, mirror control, and face recognition.
  // "Motion detected" publishes BOTH sensors' own presence topics, not just
  // radar's — the mirror only wakes once features/presence/ sees radar AND
  // distance agree (see combiner.py); a radar-only event used to be enough
  // on its own, but no longer is.
  const userModePresets: { label: string; topic: string; payload: string; extra?: { topic: string; payload: string }; dot: string }[] = [
    { label: en ? "Motion detected (radar + distance)" : "Pohyb detekován (radar + vzdálenost)", topic: TOPICS.radarPresence, payload: "present", extra: { topic: TOPICS.distancePresence, payload: "present" }, dot: "#3bd17a" },
    { label: en ? "Absence" : "Nepřítomnost", topic: TOPICS.radarPresence, payload: "absent", extra: { topic: TOPICS.distancePresence, payload: "absent" }, dot: "#8C8C81" },
    { label: en ? "Reset / sleep" : "Reset / uspání", topic: TOPICS.controlReset, payload: "1", dot: "#E5482F" },
    { label: en ? "Wake mirror" : "Probudit zrcadlo", topic: TOPICS.wake, payload: "1", dot: "#E5482F" },
    { label: (en ? "Face recognised: " : "Obličej rozpoznán: ") + name, topic: TOPICS.cameraRecognition, payload: JSON.stringify({ user: name }), dot: "#4aa8ff" },
    { label: en ? "Unknown face" : "Neznámý obličej", topic: TOPICS.cameraRecognition, payload: JSON.stringify({ user: null }), dot: "#ffc34d" },
  ];

  // Monitor mode presets: ONLY monitor control (power, brightness)
  const monitorModePresets: { label: string; topic: string; payload: string; extra?: { topic: string; payload: string }; dot: string }[] = [
    { label: en ? "💡 Power ON" : "💡 Zapnout", topic: "smartmirror/display/control/power", payload: "on", dot: "#3bd17a" },
    { label: en ? "⏾ Standby" : "⏾ Standby", topic: "smartmirror/display/control/power", payload: "standby", dot: "#8C8C81" },
    { label: en ? "Brightness: 100%" : "Jas: 100%", topic: "smartmirror/display/control/brightness", payload: "100", dot: "#3bd17a" },
    { label: en ? "Brightness: 75%" : "Jas: 75%", topic: "smartmirror/display/control/brightness", payload: "75", dot: "#3bd17a" },
    { label: en ? "Brightness: 50%" : "Jas: 50%", topic: "smartmirror/display/control/brightness", payload: "50", dot: "#ffc34d" },
    { label: en ? "Brightness: 25%" : "Jas: 25%", topic: "smartmirror/display/control/brightness", payload: "25", dot: "#8C8C81" },
    { label: en ? "Brightness: 0%" : "Jas: 0%", topic: "smartmirror/display/control/brightness", payload: "0", dot: "#8C8C81" },
  ];

  const presets = selectedTarget === "user" ? userModePresets : monitorModePresets;

  const links = [
    { name: "MQTT broker", sub: resolveMqttUrl().replace(/^wss?:\/\//, ""), dot: connected ? C.green : C.signal, stat: connected ? (en ? "connected" : "připojeno") : en ? "offline" : "odpojeno", statColor: connected ? C.green : C.signal },
    { name: "WebSocket", sub: resolveMqttUrl(), dot: connected ? C.green : C.mute, stat: connected ? (en ? "open" : "otevřeno") : en ? "closed" : "zavřeno", statColor: connected ? C.green : C.mute },
  ];

  return (
    <section style={{ padding: "18px 22px 30px", animation: "scin .28s ease" }}>
      <p style={{ ...eyebrow, margin: "0 0 6px" }}>MQTT · WS · {resolveMqttUrl().replace(/^wss?:\/\//, "")}</p>
      <h2 style={{ ...h2, marginBottom: 14 }}>{L.navComms}</h2>

      <button onClick={() => dispatch(devActions.openComms())} style={{ width: "100%", display: "flex", alignItems: "center", justifyContent: "center", gap: 9, fontFamily: "var(--mono)", fontSize: 13, borderRadius: 999, padding: "16px 18px", cursor: "pointer", border: `1px solid ${C.ink}`, background: C.ink, color: C.paper, marginBottom: 18 }}>
        <svg viewBox="0 0 24 24" style={{ width: 16, height: 16, fill: C.paper }}><path d="M3 11l18-8-8 18-2-7-8-3z" /></svg>
        {en ? "Send message" : "Odeslat zprávu"}
      </button>

      {links.map((l) => (
        <div key={l.name} style={{ display: "flex", alignItems: "center", gap: 12, padding: "16px 2px", borderBottom: `1px solid ${C.line}` }}>
          <span style={{ width: 9, height: 9, borderRadius: "50%", background: l.dot, flex: "0 0 auto" }} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 15, fontWeight: 600 }}>{l.name}</div>
            <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: C.mute, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{l.sub}</div>
          </div>
          <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: l.statColor }}>{l.stat}</span>
        </div>
      ))}

      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", margin: "18px 0 8px" }}>
        <p style={{ ...eyebrow, margin: 0 }}>{en ? "Message log" : "Záznam zpráv"}</p>
        <span style={{ fontFamily: "var(--mono)", fontSize: 10.5, color: C.mute }}>{en ? "tap for detail ›" : "klepni pro detail ›"}</span>
      </div>
      <div
        role="button"
        tabIndex={0}
        onClick={() => setLogOpen(true)}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setLogOpen(true)}
        className="mc-lift"
        style={{ background: "#0c0d0b", borderRadius: 12, padding: 12, fontFamily: "var(--mono)", fontSize: 10.5, color: "#cfcec2", minHeight: 80, cursor: "pointer" }}
      >
        {sent.length === 0 && <div style={{ color: "#6f6e66" }}>—</div>}
        {sent.slice(0, 14).map((m, i) => (
          <div key={i} style={{ display: "flex", gap: 8, padding: "3px 0", whiteSpace: "nowrap", overflow: "hidden" }}>
            <span style={{ color: "#6f6e66" }}>{m.t}</span>
            <span style={{ color: m.dirColor }}>{m.dir}</span>
            <span style={{ color: "#9fd9b0" }}>{m.topic}</span>
            <span style={{ color: "#b9b8ad", overflow: "hidden", textOverflow: "ellipsis" }}>{m.payload}</span>
          </div>
        ))}
      </div>

      {logOpen && <MessageLogDetail msgs={sent} en={en} onClose={() => setLogOpen(false)} />}

      <BottomSheet open={panel} onClose={() => dispatch(devActions.closeComms())}>
        <p style={{ ...eyebrow, margin: "0 0 4px" }}>{en ? "Send MQTT message" : "Odeslat MQTT zprávu"}</p>
        <p style={{ fontSize: 13, color: C.ink2, margin: "0 0 14px" }}>{en ? "Presets · publishes to broker" : "Předvolby · odešle na broker"}</p>

        {/* Target selector: User or Monitor */}
        <div style={{ marginBottom: 14 }}>
          <p style={{ ...eyebrow, margin: "0 0 7px" }}>{en ? "Target" : "Cíl"}</p>
          <Segmented
            options={[
              { value: "user", label: en ? "👤 User" : "👤 Uživatel" },
              { value: "monitor", label: en ? "🖥️ Monitor" : "🖥️ Monitor" }
            ]}
            value={selectedTarget}
            onChange={(v) => setSelectedTarget(v as "user" | "monitor")}
          />
        </div>

        {/* User selector (only shown when target is "user") */}
        {selectedTarget === "user" && profiles.length > 0 && (
          <div style={{ marginBottom: 14 }}>
            <p style={{ ...eyebrow, margin: "0 0 7px" }}>{en ? "Recognised person" : "Rozpoznaná osoba"}</p>
            <select
              value={name || profiles[0]?.name || ""}
              onChange={(e) => dispatch(devActions.setCommsName(e.target.value))}
              style={{
                width: "100%",
                padding: "10px 12px",
                borderRadius: 12,
                border: `1px solid ${C.line}`,
                background: C.p3,
                fontFamily: "var(--mono)",
                fontSize: 13,
                color: C.ink,
                cursor: "pointer",
              }}
            >
              {profiles.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {presets.map((p, i) => (
          <button
            key={i}
            onClick={() => {
              dispatch(fx.sendMqtt(p.topic, p.payload));
              if (p.extra) dispatch(fx.sendMqtt(p.extra.topic, p.extra.payload));
            }}
            className="mc-lift"
            style={{ width: "100%", textAlign: "left", display: "flex", alignItems: "center", gap: 11, border: `1px solid ${C.line}`, borderRadius: 12, background: C.p2, padding: "13px 14px", cursor: "pointer", marginBottom: 8 }}
          >
            <span style={{ width: 8, height: 8, borderRadius: "50%", background: p.dot, flex: "0 0 auto" }} />
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: "block", fontSize: 13.5 }}>{p.label}</span>
              <span style={{ fontFamily: "var(--mono)", fontSize: 10.5, color: C.mute }}>{p.topic}</span>
            </span>
          </button>
        ))}
      </BottomSheet>
    </section>
  );
}
