const { FakeBroker, replay, SUBSCRIPTIONS } = require("./helpers");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { beforeEach, mock, test } = require("node:test");
const { Bus, TOPICS } = require("../../js/bus");
const ProfileManager = require("../../js/profile");
const { SCAN_TIMEOUT_S } = require("../../js/profile_state");

const PROFILES = [
	{ profileId: 1, name: "Výchozí", isDefault: true },
	{ profileId: 2, name: "Domesek", isDefault: false }
];

let broker, manager, shown;
const mode = () => {
	const { mode, profileId } = broker.sent.findLast((m) => m.topic === TOPICS.state).payload;
	return `${mode} ${profileId}`;
};
const present = (value) => broker.publish(TOPICS.presence, { present: value });
const recognized = (profileId) => broker.publish(TOPICS.recognition, { profileId });
const active = (value) => broker.publish("smartmirror/core/command/active", { active: value });
const wait = (seconds) => mock.timers.tick(seconds * 1000);

beforeEach(() => {
	mock.timers.reset();
	mock.timers.enable({ apis: ["setTimeout"] });
	broker = new FakeBroker();
	const io = new EventEmitter();
	shown = [];
	io.emit = (event, data) => shown.push({ event, ...data });
	manager = new ProfileManager(io, new Bus(broker.connect));
	broker.retained.set(TOPICS.profiles, JSON.stringify({ profiles: PROFILES }));
	broker.retained.set(TOPICS.config, JSON.stringify({ profileId: 1, dimTimeoutS: 30 }));
});
const start = () => {
	manager.start();
	broker.open();
};
const begin = (state) => {
	start();
	if (state === "asleep") return;
	present(true);
	if (state !== "scanning") recognized(state === "known" ? 2 : null);
};

// --- workflows -----------------------------------------------------------------

test("workflow boot", () => {
	start();
	assert.deepEqual(broker.sent.map((m) => m.payload), [{ online: true }, { mode: "asleep", profileId: null }]);
});

for (const [id, variant, state] of [
	["arrive", "known person", "asleep"],
	["arrive", "unknown person", "asleep"],
	["arrive", "only one sensor sees somebody", "asleep"],
	["leave", "left", "known"],
	["leave", "comes right back", "known"],
	["gesture", "recognized", "unknown"],
	["gesture", "not recognized again", "unknown"],
	["gesture", "other number of fingers", "unknown"],
	["wake", "wake", "asleep"],
	["wake", "wake and nobody comes", "asleep"],
	["wake", "sleep", "known"],
	["sensor", "", "asleep"],
	["camdev", "", "asleep"]
]) {
	test(`workflow ${id}: ${variant || "-"}`, () => {
		begin(state);
		replay(broker, id, variant, () => wait(30));
	});
}

test("it listens to what the workflows say, scenes come in step 16", () => {
	assert.deepEqual(new Set([...manager.bus.subscriptions(), "smartmirror/scenes/state"]), new Set(SUBSCRIPTIONS));
});

// --- beyond the workflows ------------------------------------------------------

test("coming back during dimming cancels it", () => {
	begin("known");
	present(false);
	wait(29);
	present(true);
	wait(1000);
	assert.equal(mode(), "user 2");
});

test("coming back and being somebody else", () => {
	begin("known");
	present(false);
	present(true);
	recognized(null);
	assert.equal(mode(), "user 1");
});

test("the time of dimming comes from the settings", () => {
	begin("known");
	broker.publish(TOPICS.config, { profileId: 2, dimTimeoutS: 100 });
	present(false);
	wait(99);
	assert.equal(mode(), "dimming 2");
	wait(1);
	assert.equal(mode(), "asleep null");
});

test("the same presence again changes nothing", () => {
	begin("known");
	const before = broker.sent.length;
	present(true);
	assert.equal(broker.sent.length, before);
	present(false);
	wait(20);
	present(false);
	wait(10);
	assert.equal(mode(), "asleep null");
});

test("recognition does not wake the mirror and does not stop dimming", () => {
	start();
	recognized(2);
	assert.equal(mode(), "asleep null");
	present(true);
	recognized(2);
	present(false);
	recognized(null);
	assert.equal(mode(), "dimming 2");
});

test("without an answer of the camera the default profile is shown", () => {
	begin("scanning");
	wait(SCAN_TIMEOUT_S - 1);
	assert.equal(mode(), "scanning null");
	wait(1);
	assert.equal(mode(), "user 1");
	recognized(2);	// a late one is still good
	assert.equal(mode(), "user 2");
});

test("somebody left before being recognized", () => {
	begin("scanning");
	present(false);
	assert.equal(mode(), "dimming null");
	wait(5);
	present(true);
	assert.equal(mode(), "scanning null");
	recognized(2);
	wait(1000);
	assert.equal(mode(), "user 2");
});

test("woken from the app, and then somebody comes", () => {
	start();
	active(true);
	wait(10);
	present(true);
	wait(1000);
	assert.equal(mode(), "user 1");
	recognized(2);
	assert.equal(mode(), "user 2");
});

test("put to sleep with somebody there, it sleeps until they return", () => {
	begin("known");
	active(false);
	recognized(2);
	assert.equal(mode(), "asleep null");
	present(false);
	present(true);
	assert.equal(mode(), "scanning null");
});

test("woken again with the same person there", () => {
	begin("known");
	active(false);
	active(true);
	wait(1000);
	assert.equal(mode(), "user 1");
});

test("a deleted profile is replaced by the default one", () => {
	begin("known");
	broker.publish(TOPICS.profiles, { profiles: [PROFILES[0]] });
	assert.equal(mode(), "user 1");
});

test("a profile that does not exist counts as unknown", () => {
	begin("scanning");
	recognized(99);
	assert.equal(mode(), "user 1");
});

test("a wrong command is refused", async () => {
	start();
	broker.publish("smartmirror/core/command/active", { requestId: "a1", active: "yes" });
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(broker.payloads("smartmirror/core/result/active")[0].error, "invalidInput");
});

test("after a restart of the broker the mirror stays as it was", () => {
	begin("known");
	broker.sent.length = 0;
	broker.restart();
	assert.deepEqual(broker.sent.map((m) => m.payload), [{ online: true }, { mode: "user", profileId: 2 }]);
});

// --- browser -------------------------------------------------------------------

test("the browser gets the name, and a new one without a new state", () => {
	begin("known");
	const { event, mode, name, isKnown } = shown.at(-1);
	assert.deepEqual([event, mode, name, isKnown], ["PROFILE_STATE", "user", "Domesek", true]);
	const before = broker.sent.length;
	broker.publish(TOPICS.profiles, { profiles: [PROFILES[0], { ...PROFILES[1], name: "Dominik" }] });
	assert.equal(shown.at(-1).name, "Dominik");
	assert.equal(broker.sent.length, before);
	recognized(null);
	assert.equal(shown.at(-1).isKnown, false);
});

test("the layout follows the time, the person and the old files", () => {
	begin("known");
	const clock = [{ id: "clock", position: "top_left" }];
	const mail = [{ id: "mail", position: "top_left" }];
	manager.pages = {
		defaults: { default: clock, 2: mail },
		default: { always: { from: "* * * * *", to: "0 0 1 1 *", layout: mail } }
	};
	assert.deepEqual(manager._resolveLayout(), mail);
	recognized(null);
	assert.deepEqual(manager._resolveLayout(), mail);	// the active scene
	manager.pages.default = { wrong: { from: "nonsense", to: "x", layout: mail } };
	assert.deepEqual(manager._resolveLayout(), clock);
	manager.pages = null;
	assert.deepEqual(manager._resolveLayout(), []);
});
