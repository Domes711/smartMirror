import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";

// No StrictMode: the simulators (useRadarSimulator, useDistanceSimulator)
// publish retained MQTT state as a side effect of mounting. StrictMode's
// dev-only double-mount would run that side effect from two independent
// hook instances at once, fighting over the same broker topics — real
// daemons never double-start like that, so it would only mask bugs, not
// catch them.
createRoot(document.getElementById("root")!).render(<App />);
