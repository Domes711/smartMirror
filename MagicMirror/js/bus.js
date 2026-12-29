/**
 * Messages between the mirror and the other features. The same rules as in
 * backend/shared/bus.py, described in docs/v1/implementation.md. All topics of
 * the mirror are here, nowhere else in the core.
 *
 * Messages carry passwords, so only the topic and the requestId may be logged.
 */

const Log = require("logger");
const mqtt = require("mqtt");

const FEATURE = "core";
const BASE = `smartmirror/${FEATURE}`;

const TOPICS = {
	online: `${BASE}/online`,
	config: `${BASE}/config/set`,
	state: `${BASE}/state`,
	commands: `${BASE}/command/+`,
	profiles: "smartmirror/data/state/profiles",
	presence: "smartmirror/presence/state",
	recognition: "smartmirror/camera/event/recognition",
	scenes: "smartmirror/scenes/state"
};

const REMEMBERED_RESULTS = 200;
const REMEMBERED_RESULT_SIZE = 64 * 1024;

/** A command that failed. The code goes to whoever sent it. */
class BusError extends Error {
	constructor (code, details = {}) {
		super(code);
		this.code = code;
		this.details = details;
	}
}

class Bus {
	/**
	 * @param {Function} connect replaced in tests, see tests/core/fake_broker.js
	 */
	constructor (connect = mqtt.connect) {
		this._connect = connect;
		this._handlers = new Map();	// topic -> function(payload)
		this._commands = new Map();	// name -> function(payload), can be async
		this._results = new Map();	// "name requestId" -> text, null while it runs
		this._state = null;	// sent again on every connect
		this._ready = false;	// connected and subscribed
		this._client = null;
	}

	/** `handler(payload)` for a topic from TOPICS. Before start(). */
	on (topic, handler) {
		this._handlers.set(topic, handler);
	}

	/** `handler(payload)` returns an object or nothing, or throws BusError. */
	onCommand (name, handler) {
		this._commands.set(name, handler);
	}

	subscriptions () {
		return [...this._handlers.keys(), TOPICS.commands];
	}

	/** What is true now. Remembered and sent again on every connect. */
	state (payload) {
		this._state = JSON.stringify(payload);
		this._send(TOPICS.state, this._state, true);
	}

	/** Does not wait for the broker, it can start later. */
	start () {
		const env = process.env;
		this._client = this._connect({
			host: env.MQTT_BROKER || "127.0.0.1",
			port: Number(env.MQTT_PORT || 1883),
			username: env.MQTT_USERNAME,
			password: env.MQTT_PASSWORD,
			clientId: `smartmirror-${FEATURE}`,
			clean: true,
			resubscribe: false,	// done below, before saying it is online
			reconnectPeriod: 2000,
			will: { topic: TOPICS.online, payload: JSON.stringify({ online: false }), qos: 1, retain: true }
		});
		this._client.on("connect", () => {
			this._client.subscribe(this.subscriptions(), { qos: 1 }, (error) => {
				if (error) {
					Log.error("[Bus] could not subscribe:", error.message);
					return;
				}
				this._ready = true;
				this._send(TOPICS.online, JSON.stringify({ online: true }), true);
				if (this._state) this._send(TOPICS.state, this._state, true);
				Log.info("[Bus] connected");
			});
		});
		this._client.on("close", () => {
			this._ready = false;
		});
		this._client.on("error", (error) => Log.error("[Bus]", error.message));
		this._client.on("message", (topic, raw, packet) => this._receive(topic, raw, packet));
	}

	stop () {
		if (!this._client) return;
		// The broker does not send the last will after a normal disconnect.
		this._send(TOPICS.online, JSON.stringify({ online: false }), true);
		this._ready = false;
		this._client.end();
	}

	_send (topic, text, retain = false) {
		// Nothing is queued for later, an old message would do harm.
		if (this._ready) this._client.publish(topic, text, { qos: 1, retain });
	}

	_receive (topic, raw, packet) {
		let payload = null;
		try {
			payload = JSON.parse(raw.toString());
		} catch {
			// logged below
		}
		if (payload === null || typeof payload !== "object" || Array.isArray(payload)) {
			Log.warn(`[Bus] ${topic}: ignored, not a JSON object`);
			return;
		}
		const handler = this._handlers.get(topic);
		if (handler) {
			try {
				handler(payload);
			} catch (error) {
				this._logCrash(topic, null, error);
			}
			return;
		}
		if (packet && packet.retain) {
			// It would run again after every start.
			Log.warn(`[Bus] ${topic}: ignored, a command must not be retained`);
			return;
		}
		this._runCommand(topic.split("/").pop(), payload);
	}

	async _runCommand (name, { requestId, ...payload }) {
		const handler = this._commands.get(name);
		if (!handler || (requestId !== undefined && (typeof requestId !== "string" || !requestId))) {
			Log.warn(`[Bus] command ${name}: ignored, unknown or with a wrong requestId`);
			return;
		}
		if (requestId && this._isRepeated(name, requestId)) return;

		let answer;
		try {
			answer = { status: "done", ...await handler(payload) };
		} catch (error) {
			if (error instanceof BusError) {
				answer = { status: "error", error: error.code, ...error.details };
			} else {
				this._logCrash(name, requestId, error);
				answer = { status: "error", error: "failed" };
			}
		}
		if (!requestId) return;
		const text = JSON.stringify({ requestId, ...answer });
		if (text.length > REMEMBERED_RESULT_SIZE) this._results.delete(`${name} ${requestId}`);
		else this._results.set(`${name} ${requestId}`, text);
		this._send(`${BASE}/result/${name}`, text);
	}

	/** The broker can deliver a command twice. It is done only once. */
	_isRepeated (name, requestId) {
		const key = `${name} ${requestId}`;
		if (!this._results.has(key)) {
			this._results.set(key, null);
			if (this._results.size > REMEMBERED_RESULTS) {
				this._results.delete(this._results.keys().next().value);
			}
			return false;
		}
		const text = this._results.get(key);
		if (text) this._send(`${BASE}/result/${name}`, text);
		return true;
	}

	/** Without the text of the error, it can quote the payload. */
	_logCrash (what, requestId, error) {
		const places = String(error.stack || "").split("\n").filter((line) => line.startsWith("    at ")).join("\n");
		Log.error(`[Bus] ${what}: ${error.name}, requestId ${requestId}\n${places}`);
	}
}

module.exports = { Bus, BusError, TOPICS };
