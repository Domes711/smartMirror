const { FakeBroker, logged } = require("./helpers");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { beforeEach, mock, test } = require("node:test");
const { Bus, TOPICS } = require("../../js/bus");
const { DRAW_TIMEOUT_S } = require("../../js/messages");
const ProfileManager = require("../../js/profile");

const PROFILES = [
	{ profileId: 1, name: "Výchozí", isDefault: true },
	{ profileId: 2, name: "Domesek", isDefault: false }
];

let broker, manager, browser, lists;
let isOpen;	// whether a browser draws what it gets
const wait = (seconds) => mock.timers.tick(seconds * 1000);
const settle = () => new Promise((resolve) => setImmediate(resolve));
const onMirror = () => (lists.at(-1) || []).map((m) => m.messageId);
const present = (value) => broker.publish(TOPICS.presence, { present: value });
const hide = (messageId) => broker.publish("smartmirror/core/command/message-hide", { messageId });
const send = (messageId, remainingS = 60, more = {}) => broker.publish("smartmirror/core/command/message", { requestId: `v${messageId}-${remainingS}`, messageId, profileId: 2, message: "Hello", remainingS, ...more });
const answers = async () => {
	await settle();
	return broker.payloads("smartmirror/core/result/message").map((r) => r.error || r.status);
};

beforeEach(() => {
	mock.timers.reset();
	mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
	broker = new FakeBroker();
	browser = new EventEmitter();
	lists = [];
	isOpen = true;
	const io = new EventEmitter();
	const connect = io.emit.bind(io, "connection", browser);
	io.emit = (event, data) => {
		if (event !== "MESSAGES") return;
		lists.push(data);
		if (isOpen) browser.emit("MESSAGES_DRAWN", data.map((m) => m.messageId));
	};
	manager = new ProfileManager(io, { modules: [], loadModule: async () => {}, unloadModule: async () => {} }, new Bus(broker.connect));
	broker.retained.set(TOPICS.profiles, JSON.stringify({ profiles: PROFILES }));
	broker.retained.set(TOPICS.config, JSON.stringify({ profileId: 1, dimTimeoutS: 30 }));
	manager.start();
	broker.open();
	connect();
	present(true);
	broker.publish(TOPICS.recognition, { profileId: 2 });
	lists.length = 0;
});

test("a message is confirmed when it is drawn and hidden after its time", async () => {
	send(4);
	assert.deepEqual(lists, [[{ messageId: 4, text: "Hello" }]]);
	assert.deepEqual(await answers(), ["done"]);
	assert.deepEqual(broker.sent.at(-1).payload, { requestId: "v4-60", status: "done" });
	wait(59);
	assert.deepEqual(onMirror(), [4]);
	wait(1);
	assert.deepEqual(onMirror(), []);
});

test("without a browser it is not confirmed and does not appear later", async () => {
	isOpen = false;
	send(4);
	wait(DRAW_TIMEOUT_S - 1);
	assert.deepEqual(await answers(), []);
	wait(1);
	assert.deepEqual(await answers(), ["notShown"]);
	assert.deepEqual(onMirror(), []);
	browser.emit("MESSAGES_DRAWN", [4]);	// too late
	assert.deepEqual(await answers(), ["notShown"]);
});

test("the time runs from drawing, not from the command", async () => {
	isOpen = false;
	send(4, 60);
	wait(4);
	browser.emit("MESSAGES_DRAWN", [4]);
	wait(59);
	browser.emit("MESSAGES_DRAWN", [4]);	// a page opened again does not start it over
	assert.deepEqual(onMirror(), [4]);
	wait(1);
	assert.deepEqual(onMirror(), []);
	assert.deepEqual(await answers(), ["done"]);
});

test("it is only for its person", async () => {
	send(4, 60, { profileId: 1 });
	assert.deepEqual(await answers(), ["notShown"]);
	assert.deepEqual(lists, []);
});

test("it stays during dimming, but a new one is not shown then", async () => {
	send(4);
	present(false);
	send(5);
	assert.deepEqual((await answers()).sort(), ["done", "notShown"]);
	wait(10);
	present(true);
	assert.deepEqual(onMirror(), [4]);
	wait(50);
	assert.deepEqual(onMirror(), []);
});

test("it disappears when the mirror falls asleep or somebody else comes", () => {
	send(4, 600);
	present(false);
	wait(30);
	assert.deepEqual(onMirror(), []);
	present(true);
	broker.publish(TOPICS.recognition, { profileId: 2 });
	send(4, 500);
	assert.deepEqual(onMirror(), [4]);
	broker.publish(TOPICS.recognition, { profileId: null });
	assert.deepEqual(onMirror(), []);
});

test("somebody who left before it was drawn did not see it", async () => {
	send(4);
	isOpen = false;
	send(5);
	present(false);
	assert.deepEqual(await answers(), ["done", "notShown"]);
	assert.deepEqual(onMirror(), [4]);
});

test("more messages at once, each with its own time", () => {
	send(4, 60);
	send(5, 20);
	assert.deepEqual(onMirror(), [4, 5]);
	wait(20);
	assert.deepEqual(onMirror(), [4]);
	hide(4);
	assert.deepEqual(onMirror(), []);
	const { length } = lists;
	hide(99);
	assert.equal(lists.length, length);
});

test("the same message again has the new time", async () => {
	send(4, 60);
	wait(10);
	send(4, 100);
	wait(99);
	assert.deepEqual(onMirror(), [4]);
	wait(1);
	assert.deepEqual(onMirror(), []);
	assert.deepEqual(await answers(), ["done", "done"]);
});

test("a very long time does not end at once", () => {
	send(4, 60 * 60 * 24 * 60);
	wait(3600);
	assert.deepEqual(onMirror(), [4]);
});

test("an opened page gets what is on the mirror", () => {
	send(4);
	lists.length = 0;
	manager.io.listeners("connection")[0](new EventEmitter());
	assert.deepEqual(onMirror(), [4]);
});

test("wrong messages are refused and the text is never in the log", async () => {
	send(1, 0);
	send(2, 60, { message: "" });
	send("x", 60);
	send(3, 60, { message: "very-private" });
	browser.emit("MESSAGES_DRAWN", "nonsense");
	assert.deepEqual(await answers(), ["invalidInput", "invalidInput", "invalidInput", "done"]);
	assert.ok(!logged.join().includes("very-private"));
});
