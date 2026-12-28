const { FakeBroker, logged } = require("./helpers");
const assert = require("node:assert/strict");
const { beforeEach, test } = require("node:test");
const { Bus, BusError, TOPICS } = require("../../js/bus");

const COMMAND = "smartmirror/core/command/active";
const RESULT = "smartmirror/core/result/active";
const settle = () => new Promise((resolve) => setImmediate(resolve));

let broker, bus;
beforeEach(() => {
	broker = new FakeBroker();
	bus = new Bus(broker.connect);
	logged.length = 0;
});
const start = () => {
	bus.start();
	broker.open();
};

test("online comes first and then the state", () => {
	bus.state({ mode: "asleep" });
	start();
	assert.deepEqual(broker.sent, [
		{ topic: TOPICS.online, payload: { online: true }, retain: true },
		{ topic: TOPICS.state, payload: { mode: "asleep" }, retain: true }
	]);
	assert.deepEqual(JSON.parse(broker.options.will.payload), { online: false });
	assert.equal(broker.options.will.retain, true);
});

test("after a restart of the broker the current state is sent again", () => {
	start();
	bus.state({ mode: "asleep" });
	broker.client.emit("close");
	bus.state({ mode: "user" });	// during the outage
	broker.sent.length = 0;
	broker.open();
	assert.deepEqual(broker.sent.map((m) => m.payload), [{ online: true }, { mode: "user" }]);
});

test("a normal stop says offline", () => {
	start();
	bus.stop();
	assert.deepEqual(broker.sent.at(-1).payload, { online: false });
	assert.ok(broker.ended);
});

test("a command gets one result with the same requestId", async () => {
	bus.onCommand("active", async (payload) => ({ got: payload }));
	start();
	broker.publish(COMMAND, { requestId: "a1", active: true });
	await settle();
	assert.deepEqual(broker.payloads(RESULT), [{ requestId: "a1", status: "done", got: { active: true } }]);
});

test("errors become codes and never quote the payload", async () => {
	bus.onCommand("active", ({ password }) => {
		if (password) throw new Error(password);
		throw new BusError("notShown", { why: 1 });
	});
	start();
	broker.publish(COMMAND, { requestId: "a1" });
	broker.publish(COMMAND, { requestId: "a2", password: "secret" });
	await settle();
	assert.deepEqual(broker.payloads(RESULT), [
		{ requestId: "a1", status: "error", error: "notShown", why: 1 },
		{ requestId: "a2", status: "error", error: "failed" }
	]);
	assert.ok(logged.join().includes("a2") && !logged.join().includes("secret"));
});

test("a repeated command is done once and gets the same result", async () => {
	let done = 0;
	bus.onCommand("active", async () => ({ n: ++done }));
	start();
	broker.publish(COMMAND, { requestId: "a1" });
	broker.publish(COMMAND, { requestId: "a1" });	// the first one still runs
	await settle();
	broker.publish(COMMAND, { requestId: "a1" });
	await settle();
	assert.equal(done, 1);
	assert.deepEqual(broker.payloads(RESULT).map((p) => p.n), [1, 1]);
});

test("without a requestId there is no result, and wrong commands are ignored", async () => {
	let done = 0;
	bus.onCommand("active", () => {
		done++;
	});
	start();
	broker.publish(COMMAND, {});
	for (const requestId of [5, "", null, {}]) broker.publish(COMMAND, { requestId });
	broker.publish("smartmirror/core/command/dance", { requestId: "a1" });
	for (const text of ["", "{", "[]", "5", "null"]) broker.publish(COMMAND, text);
	broker.client.emit("message", COMMAND, Buffer.from("{}"), { retain: true });
	await settle();
	assert.equal(done, 1);
	assert.equal(broker.sent.length, 1);	// only online
});

test("a crash of a handler does not stop the mirror", () => {
	const seen = [];
	bus.on(TOPICS.presence, ({ present }) => {
		seen.push(present);
		throw new Error("x");
	});
	start();
	broker.publish(TOPICS.presence, { present: true });
	broker.publish(TOPICS.presence, { present: false });
	assert.deepEqual(seen, [true, false]);
});
