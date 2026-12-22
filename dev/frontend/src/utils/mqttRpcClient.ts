import { publish } from "./mqtt";

/**
 * Browser-side mirror of frontend/src/services/mqttRpc.ts — calls an MQTT
 * RPC endpoint (backend/shared/mqtt_client.py's MqttClient.serve()) and
 * resolves with the reply:
 *
 *   request  → `topic`             {"_rid": …, "_reply": …, <args>}
 *   reply    → payload["_reply"]   {"_rid": …, "ok": true,  …result}
 *
 * One reply topic for this whole tab (not per call), matching mqttRpc.ts.
 */
// Under smartmirror/ so it's covered by mqtt.ts's ALL_TOPICS ("smartmirror/#")
// subscribe — no separate subscription needed.
const REPLY_TOPIC = "smartmirror/dev-hw-sim/rpc-reply/" + Math.random().toString(16).slice(2, 10);

interface Waiter {
  resolve: (value: Record<string, unknown>) => void;
  reject: (reason: Error) => void;
  timer: ReturnType<typeof setTimeout>;
}

const waiters = new Map<string, Waiter>();

/** Call from the app's shared onMessage dispatcher. */
export function handleRpcReply(topic: string, payload: string): boolean {
  if (topic !== REPLY_TOPIC) return false;
  let msg: { _rid?: string; ok?: boolean; error?: string; [k: string]: unknown };
  try {
    msg = JSON.parse(payload);
  } catch {
    return true;
  }
  const rid = msg._rid;
  if (!rid) return true;
  const waiter = waiters.get(rid);
  if (!waiter) return true;
  waiters.delete(rid);
  clearTimeout(waiter.timer);
  if (msg.ok === false) {
    waiter.reject(new Error(msg.error || "RPC error"));
  } else {
    const { _rid: _r, ok: _ok, ...result } = msg;
    waiter.resolve(result);
  }
  return true;
}

const DEFAULT_TIMEOUT_MS = 8000;

export function rpcCall(
  topic: string,
  args: Record<string, unknown> = {},
  timeoutMs = DEFAULT_TIMEOUT_MS
): Promise<Record<string, unknown>> {
  const rid = Math.random().toString(16).slice(2, 10) + Date.now().toString(16);
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      waiters.delete(rid);
      reject(new Error(`RPC timeout: ${topic}`));
    }, timeoutMs);
    waiters.set(rid, { resolve, reject, timer });
    publish(topic, { ...args, _rid: rid, _reply: REPLY_TOPIC });
  });
}
