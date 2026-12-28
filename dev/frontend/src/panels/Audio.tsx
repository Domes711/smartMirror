// The microphone and the speaker: the assistant, a test recording, the volume.
import { useState } from "react";
import { isOnline, send, type Topics } from "../api";
import { Card, Slider, Toggle, useCommand } from "../ui";

export function Audio({ topics }: { topics: Topics }) {
  const [seconds, setSeconds] = useState(3);
  const [recording, setRecording] = useState(false);
  const [sound, setSound] = useState("");
  const [failure, setFailure] = useState("");
  const { run, error } = useCommand();
  const micOnline = isOnline(topics, "mic");
  const listens = micOnline && topics["smartmirror/mic/state"]?.active === true;
  const speaker = isOnline(topics, "speaker") ? topics["smartmirror/speaker/state"] : undefined;

  const record = async () => {
    setRecording(true);
    setSound("");
    const result = await send("mic", "record", { seconds });
    setFailure(result.ok ? "" : `record: ${result.error}`);
    if (result.ok) setSound(`data:${result.data.type};base64,${result.data.data}`);
    setRecording(false);
  };

  return (
    <Card title="Zvuk" online={micOnline} note={listens ? "asistent poslouchá" : "asistent neposlouchá"}>
      <div className="row">
        <Toggle on={listens} disabled={!micOnline} label="Asistent"
          onChange={(active) => run("mic", "active", { active })} />
        <span>Asistent</span>
      </div>
      <div className="row wrap">
        <input className="short" type="number" min={1} max={30} value={seconds} aria-label="Délka nahrávky"
          onChange={(e) => setSeconds(Number(e.target.value))} />
        <span>s</span>
        <button type="button" disabled={recording || !micOnline} onClick={record}>
          {recording ? "Nahrávám…" : "Zkusit mikrofon"}
        </button>
        {sound && <audio controls src={sound} />}
      </div>
      <Slider label="Hlasitost" value={speaker?.volume as number | undefined}
        onDone={(volume) => run("data", "config-save", { device: "speaker", values: { volume } })} />
      {failure && <p className="error" role="alert">{failure}</p>}
      {error}
    </Card>
  );
}
