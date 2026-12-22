import { publish } from "./mqtt";

/**
 * Browser-side mirror of backend/shared/mqtt_client.py's `MqttClient.serve()`
 * — answers an MQTT RPC request exactly like a real daemon would:
 *
 *   request  → `topic`             {"_rid": …, "_reply": …, <args>}
 *   reply    → payload["_reply"]   {"_rid": …, "ok": true,  …result}
 *
 * Call from the app's single onMessage dispatcher (there's already one
 * subscription to `smartmirror/#` — no need for a second mqtt.js listener
 * per simulated RPC endpoint).
 */
export function handleRpc(
  topic: string,
  payload: string,
  rpcTopic: string,
  handler: (req: Record<string, unknown>) => Record<string, unknown>
): boolean {
  if (topic !== rpcTopic) return false;
  let req: Record<string, unknown>;
  try {
    req = JSON.parse(payload);
  } catch {
    return true;
  }
  const replyTo = req._reply as string | undefined;
  const rid = req._rid;
  if (!replyTo) return true; // fire-and-forget caller, nothing to answer
  try {
    const result = handler(req);
    publish(replyTo, { _rid: rid, ok: true, ...result });
  } catch (e) {
    publish(replyTo, { _rid: rid, ok: false, error: String(e) });
  }
  return true;
}
