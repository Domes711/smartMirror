"""Files of an empty module. It works right away, also its preview, so the agent
only changes it."""

import json


def module_js(name: str, description: str = "") -> str:
    cls = "".join(c for c in name.lower() if c.isalnum())
    desc_js = json.dumps(description or name)
    return f"""/* {name}.js — frontend (Module.register). Scaffolded by the AI module builder. */
Module.register("{name}", {{
  defaults: {{
    updateInterval: 60 * 1000,
  }},

  getStyles() {{
    return ["{name}.css"];
  }},

  start() {{
    Log.info("[{name}] started");
    this.viewModel = null;
  }},

  socketNotificationReceived(notification, payload) {{
    // Data from node_helper.js arrives here. Call this.updateDom() to re-render.
  }},

  getDom() {{
    const wrap = document.createElement("div");
    wrap.className = "{cls}";
    wrap.textContent = {desc_js};
    return wrap;
  }},
}});
"""


def module_css(name: str) -> str:
    cls = "".join(c for c in name.lower() if c.isalnum())
    return f"""/* {name}.css — mirror style: light text on a dark/transparent background. */
.{cls} {{
  color: #fff;
  font-size: 18px;
  line-height: 1.3;
}}
"""


def node_helper_js(name: str) -> str:
    notif = name.upper().replace("-", "_")
    return f"""/* node_helper.js — backend (network calls, file IO, secrets). Delete if unused. */
const NodeHelper = require("node_helper");
const Log = require("logger");

module.exports = NodeHelper.create({{
  start() {{
    Log.info("[{name}] node_helper started");
  }},

  socketNotificationReceived(notification, payload) {{
    // Do background work here, then:
    // this.sendSocketNotification("{notif}_DATA", data);
  }},
}});
"""


def package_json(name: str, description: str = "") -> str:
    return json.dumps({
        "name": name.lower(),
        "version": "0.1.0",
        "description": description or f"MagicMirror module {name}",
        "main": f"{name}.js",
        "private": True,
        "dependencies": {},
    }, indent=2) + "\n"


def demo_html(name: str) -> str:
    return f"""<!doctype html>
<html lang="cs">
<head>
<meta charset="utf-8">
<title>{name}</title>
<link rel="stylesheet" href="{name}.css">
<style>body {{ margin: 0; padding: 24px; background: #000; color: #fff; font-family: Roboto, sans-serif; }}</style>
</head>
<body>
<div id="mirror"></div>
<script>
// A stand-in for MagicMirror, so that the module can be seen without it.
window.Log = console;
window.MM = {{}};
let mod;
window.Module = {{
  register(name, definition) {{
    mod = Object.assign({{}}, definition, {{
      name, identifier: "demo", config: Object.assign({{}}, definition.defaults),
      sendSocketNotification() {{}}, file: (path) => path, translate: (key) => key,
      updateDom() {{ document.getElementById("mirror").replaceChildren(mod.getDom()); }},
    }});
  }},
}};
</script>
<script src="{name}.js"></script>
<script>
window.DEMO_STATES = [
  {{ id: "normal", label: "Normal", apply(mod) {{ mod.updateDom(); }} }},
];
window.addEventListener("message", (ev) => {{
  const msg = ev.data || {{}};
  if (msg.type === "set-state" && msg.id) {{
    const s = window.DEMO_STATES.find((x) => x.id === msg.id);
    if (s) s.apply(mod);
  }}
}});
if (window.parent !== window) {{
  window.parent.postMessage({{ type: "states", states: window.DEMO_STATES.map(({{ id, label }}) => ({{ id, label }})) }}, "*");
}}
mod.start();
window.DEMO_STATES[0].apply(mod);
</script>
</body>
</html>
"""


def scaffold(name: str, description: str = "") -> dict:
    """File -> its text."""
    return {
        f"{name}.js": module_js(name, description),
        f"{name}.css": module_css(name),
        "node_helper.js": node_helper_js(name),
        "package.json": package_json(name, description),
        "demo.html": demo_html(name),
        "fields.json": "[]\n",
    }
