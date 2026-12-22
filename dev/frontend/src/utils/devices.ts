/**
 * One entry per hardware-owning backend feature that dev/run.sh does NOT
 * start a real daemon for AND has no dedicated simulator of its own.
 * Toggling a box here publishes the same retained STATUS/STATE shape the
 * real daemon would, so anything listening on the broker (MagicMirror core,
 * the main frontend) sees a device go online/offline exactly like the real
 * thing.
 *
 * Currently empty: radar, distance and display each outgrew this generic
 * shape and got their own simulator (useRadarSimulator / useDistanceSimulator
 * / useDisplaySimulator) that runs real decision logic and serves real
 * CONTROL/RPC topics — none of them reduces to "toggle publishes a status
 * payload". Camera isn't here either — dev/run.sh starts the real
 * features.camera.daemon against this machine's webcam (see
 * backend/features/camera/webcam_source.py), so CameraBox just reads its
 * actual MQTT state. Kept around as a slot for a future HW-owning feature
 * that's simple enough not to need its own simulator.
 */
export interface Device {
  id: string;
  label: string;
  sub: string;
  /** Topic this device's own status/state is retained on. */
  statusTopic: string;
  /** Build the retained payload for a given on/off flip. */
  buildPayload: (active: boolean) => Record<string, unknown>;
}

export const DEVICES: Device[] = [];
