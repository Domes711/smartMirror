import mqtt, { type MqttClient } from "mqtt";

/** Resolve the broker WS URL: explicit env, else ws://<page-host>:9001
 * (dev/run.sh's local mosquitto — see dev/mosquitto.dev.conf). */
export function resolveMqttUrl(): string {
  const env = import.meta.env.VITE_MQTT_URL as string | undefined;
  if (env) return env;
  const host = typeof location !== "undefined" ? location.hostname : "127.0.0.1";
  return `ws://${host}:9001`;
}

export const ALL_TOPICS = "smartmirror/#";

let client: MqttClient | null = null;

export interface MqttHandlers {
  onConnect?: () => void;
  onClose?: () => void;
  onMessage?: (topic: string, payload: string) => void;
}

export function connectMqtt(handlers: MqttHandlers): MqttClient {
  const url = resolveMqttUrl();
  client = mqtt.connect(url, {
    reconnectPeriod: 2000,
    connectTimeout: 8000,
    clientId: "hw-sim-" + Math.random().toString(16).slice(2, 8),
  });
  client.on("connect", () => {
    client?.subscribe(ALL_TOPICS);
    handlers.onConnect?.();
  });
  client.on("close", () => handlers.onClose?.());
  client.on("message", (topic, payload) => handlers.onMessage?.(topic, payload.toString()));
  client.on("error", (e) => console.warn("[mqtt]", e.message));
  return client;
}

export function publish(topic: string, payload: unknown, retain = false): void {
  const msg = typeof payload === "string" ? payload : JSON.stringify(payload ?? "");
  client?.publish(topic, msg, { qos: 1, retain });
}

export function isConnected(): boolean {
  return !!client?.connected;
}
