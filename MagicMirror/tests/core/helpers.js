/**
 * A broker in memory and the workflows from docs/v1/workflows.html, for tests
 * of the core. Run them with `node --test "tests/core/*.test.js"`.
 */

require("../../js/alias-resolver");

const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const Log = require("logger");

const logged = [];
for (const level of ["info", "log", "warn", "error"]) Log[level] = (...parts) => logged.push(parts.join(" "));

global.root_path = path.resolve(__dirname, "no-such-folder");

const RETAINED = ["online", "config", "state"];
const kindOf = (topic) => topic.split("/")[2];
const matches = (filter, topic) => {
	const wanted = filter.split("/");
	const parts = topic.split("/");
	return wanted.length === parts.length && wanted.every((w, i) => w === "+" || w === parts[i]);
};

/** Stands for the package `mqtt`: broker.connect is given to Bus. */
class FakeBroker {
	constructor () {
		this.sent = [];	// { topic, payload, retain } from the mirror
		this.retained = new Map();
		this.connect = (options) => {
			this.options = options;
			this.client = new EventEmitter();
			this.client.subscribe = (filters, _options, done) => {
				this.filters = filters;
				done(null);
				for (const [topic, text] of this.retained) this._deliver(topic, text, true);
			};
			this.client.publish = (topic, text, { retain }) => {
				this.sent.push({ topic, payload: JSON.parse(text), retain });
				if (retain) this.retained.set(topic, text);
			};
			this.client.end = () => {
				this.ended = true;
			};
			return this.client;
		};
	}

	open () {
		this.client.emit("connect");
	}

	restart () {
		this.retained.clear();
		this.client.emit("close");
		this.open();
	}

	/** Somebody else sends a message. A text is sent as it is. */
	publish (topic, payload, retain = RETAINED.includes(kindOf(topic))) {
		const text = typeof payload === "string" ? payload : JSON.stringify(payload);
		if (retain) this.retained.set(topic, text);
		this._deliver(topic, text, false);
	}

	_deliver (topic, text, retain) {
		if (this.filters.some((f) => matches(f, topic))) {
			this.client.emit("message", topic, Buffer.from(text), { retain });
		}
	}

	payloads (topic) {
		return this.sent.filter((m) => m.topic === topic).map((m) => m.payload);
	}
}

const html = fs.readFileSync(path.resolve(__dirname, "../../../docs/v1/workflows.html"), "utf8");
const start = "<script type=\"application/json\" id=\"workflow-data\">";
const from = html.indexOf(start) + start.length;
const DATA = JSON.parse(html.slice(from, html.indexOf("</script>", from)));

/** Every message of one variant: { from, to, topic, data }. */
const messagesOf = (id, name) => {
	const workflow = DATA.groups.flatMap((g) => g.workflows).find((w) => w.id === id);
	const variant = workflow.variants.find((v) => v.name === name);
	assert.ok(variant, `${id} has no variant ${name}`);
	return variant.steps.flatMap((s) => (s.messages || []).map((m) => ({ from: s.from, ...m })));
};

/**
 * Play one variant for the core. Its messages have to be the same, in the same
 * order. `passTime` is called when the next one has not come yet.
 */
const replay = (broker, id, name, passTime = () => {}) => {
	broker.sent.length = 0;
	const expected = [];
	for (const m of messagesOf(id, name)) {
		if (m.from === "core") {
			expected.push({ topic: m.topic, payload: m.data });
			if (broker.sent.length < expected.length) passTime();
		} else if (m.to.includes("core")) {
			broker.publish(m.topic, m.data);
		}
	}
	assert.deepEqual(broker.sent.map(({ topic, payload }) => ({ topic, payload })), expected);
};

module.exports = { FakeBroker, replay, logged, SUBSCRIPTIONS: DATA.subscriptions.core };
