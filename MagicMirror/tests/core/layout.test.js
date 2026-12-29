const { FakeBroker, logged, replay } = require("./helpers");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { after, beforeEach, mock, test } = require("node:test");
const { Bus, TOPICS } = require("../../js/bus");
const ProfileManager = require("../../js/profile");

const { PREVIEW_TIMEOUT_S } = ProfileManager;
const noFolder = global.root_path;
const folder = fs.mkdtempSync(path.join(os.tmpdir(), "layout-"));
fs.mkdirSync(path.join(folder, "config"));
global.root_path = folder;
after(() => {
	global.root_path = noFolder;
	fs.rmSync(folder, { recursive: true });
});

const PROFILES = [
	{ profileId: 1, name: "Výchozí", isDefault: true },
	{ profileId: 2, name: "Domesek", isDefault: false },
	{ profileId: 3, name: "Nový", isDefault: false }
];
const place = (id, position = "top_left") => ({ id: String(id), position });
const aModule = (id, name = "clock", config = {}) => ({ id: String(id), module: name, placement: "region", config });
const write = (pages, modules) => {
	fs.writeFileSync(path.join(folder, "config", "pages.js"), `module.exports = ${JSON.stringify(pages)};`);
	fs.writeFileSync(path.join(folder, "config", "modules.js"), `module.exports = ${JSON.stringify(modules)};`);
};
const PAGES = { defaults: { 1: [place(1)], 2: [place(2)] }, 1: {}, 2: {} };
const MODULES = [aModule(1), aModule(2, "MMM-Mail", { host: "a" })];

let broker, manager, shown, running, loaded, version;
const wait = (seconds) => mock.timers.tick(seconds * 1000);
const settle = () => new Promise((resolve) => setImmediate(resolve));
const events = () => shown.map((s) => s.event);
const ready = () => broker.publish(TOPICS.scenes, { layoutVersion: ++version, restarted: false });
const preview = (payload) => broker.publish("smartmirror/core/command/preview", payload);
const load = async (payload) => {
	broker.publish("smartmirror/core/command/module-load", { requestId: `s${++version}`, ...payload });
	await settle();
	return broker.payloads("smartmirror/core/result/module-load").at(-1);
};
const comes = (profileId) => {
	broker.publish(TOPICS.presence, { present: true });
	broker.publish(TOPICS.recognition, { profileId });
};

beforeEach(() => {
	mock.timers.reset();
	mock.timers.enable({ apis: ["setTimeout", "setInterval", "Date"], now: new Date(2026, 11, 28, 7, 0, 30) });
	write(PAGES, MODULES);
	broker = new FakeBroker();
	shown = [];
	loaded = [];
	version = 0;
	running = structuredClone(MODULES);	// what the web server gives to the browser
	const io = new EventEmitter();
	io.emit = (event, data) => shown.push({ event, ...data });
	const loadModule = async (name) => {
		if (name === "broken") throw new Error("secret");
		loaded.push(name);
	};
	manager = new ProfileManager(io, { modules: running, loadModule, unloadModule: async (name) => loaded.push(`-${name}`) }, new Bus(broker.connect));
	broker.retained.set(TOPICS.profiles, JSON.stringify({ profiles: PROFILES }));
	manager.start();
	broker.open();
	shown.length = 0;
});

// --- which scene ---------------------------------------------------------------

test("everybody sees their own scenes, a profile without any the default ones", () => {
	comes(2);
	assert.deepEqual(shown.at(-1).layout, [place(2)]);
	broker.publish(TOPICS.recognition, { profileId: 3 });
	assert.equal(shown.at(-1).profileId, 3);
	assert.deepEqual(shown.at(-1).layout, [place(1)]);
	broker.publish(TOPICS.recognition, { profileId: null });
	assert.deepEqual(shown.at(-1).layout, [place(1)]);
});

test("the scene that started later wins, a wrong time is skipped", () => {
	write({ ...PAGES, 2: {
		5: { from: "0 6 * * *", to: "59 8 * * *", layout: [place(5)] },
		6: { from: "30 6 * * *", to: "59 7 * * *", layout: [place(6)] },
		7: { from: "nonsense", to: "x", layout: [place(7)] },
		8: { from: "0 5 * * *", to: "30 5 * * *", layout: [place(8)] }
	} }, MODULES);
	ready();
	comes(2);
	assert.deepEqual(shown.at(-1).layout, [place(6)]);
});

test("a scene starts and ends also when nothing else happens", () => {
	write({ ...PAGES, 2: { 5: { from: "1 7 * * *", to: "3 7 * * *", layout: [place(5)] } } }, MODULES);
	ready();
	comes(2);
	const states = broker.sent.length;
	shown.length = 0;
	wait(10);
	assert.equal(shown.length, 0);
	wait(60);
	assert.deepEqual(shown.map((s) => s.layout), [[place(5)]]);
	wait(120);
	assert.deepEqual(shown.map((s) => s.layout), [[place(5)], [place(2)]]);
	assert.equal(broker.sent.length, states);
});

// --- new files -----------------------------------------------------------------

test("a new version is shown, the same one again is not", () => {
	write({ ...PAGES, defaults: { 1: [place(2)] } }, MODULES);
	ready();
	assert.deepEqual(shown.map((s) => [s.event, s.layout]), [["PROFILE_STATE", [place(2)]]]);
	broker.publish(TOPICS.scenes, { layoutVersion: version, restarted: false });
	assert.equal(shown.length, 1);
});

test("a lower version is new too", () => {
	broker.publish(TOPICS.scenes, { layoutVersion: 9 });
	broker.publish(TOPICS.scenes, { layoutVersion: 4 });
	assert.equal(shown.length, 2);
});

test("changed settings or a removed module open the page again", () => {
	const held = running;
	write(PAGES, [aModule(1), aModule(2, "MMM-Mail", { host: "b" })]);
	ready();
	assert.deepEqual(events(), ["RELOAD"]);
	assert.equal(held[1].config.host, "b");	// what the opened page gets
	write(PAGES, [aModule(1)]);
	ready();
	assert.deepEqual(events(), ["RELOAD", "RELOAD"]);
	assert.equal(held.length, 1);
});

test("damaged files do not empty the mirror", () => {
	for (const file of ["pages.js", "modules.js"]) fs.writeFileSync(path.join(folder, "config", file), "module.exports = [");
	ready();
	assert.deepEqual(events(), ["PROFILE_STATE"]);
	assert.deepEqual(shown[0].layout, [place(1)]);
	assert.equal(running.length, 2);
});

// --- new modules ---------------------------------------------------------------

test("workflow ssave: with a new module", async () => {
	write(PAGES, [...MODULES, aModule(12, "MMM-Mail", { host: "imap.seznam.cz" })]);
	const answer = await load({ profileModuleId: 12, moduleName: "MMM-Mail", moduleConfig: { host: "imap.seznam.cz" } });
	assert.equal(answer.status, "done");
	assert.deepEqual(loaded, ["MMM-Mail"]);
	assert.deepEqual(shown, [{ event: "MODULE_HOT_LOAD", moduleName: "MMM-Mail", moduleId: "12", moduleConfig: { host: "imap.seznam.cz" } }]);
	assert.equal(running.at(-1).id, "12");	// a page opened right now has it too
	ready();
	assert.deepEqual(events(), ["MODULE_HOT_LOAD", "PROFILE_STATE"]);
});

test("a module that covers the mirror opens the page again", async () => {
	write(PAGES, [...MODULES, { ...aModule(12, "alert"), placement: "overlay" }]);
	await load({ profileModuleId: 12, moduleName: "alert", moduleConfig: {} });
	ready();
	assert.deepEqual(events(), ["MODULE_HOT_LOAD", "RELOAD"]);
});

test("a module that is already there is not added twice, another one replaces it", async () => {
	await load({ profileModuleId: 1, moduleName: "clock", moduleConfig: {} });
	assert.deepEqual(events(), []);
	await load({ profileModuleId: 1, moduleName: "weather", moduleConfig: {} });
	assert.deepEqual(events(), ["RELOAD"]);
	assert.deepEqual(running.map((m) => m.module), ["weather", "MMM-Mail"]);
});

test("a module that cannot be loaded is refused and forgotten", async () => {
	const answer = await load({ profileModuleId: 12, moduleName: "broken", moduleConfig: {} });
	assert.deepEqual([answer.status, answer.error], ["error", "failed"]);
	assert.equal(running.length, 2);
	assert.deepEqual(shown, []);
	assert.ok(!logged.join().includes("secret"));
});

test("wrong modules are refused", async () => {
	for (const wrong of [
		{ moduleName: "../x" }, { moduleName: ".." }, { moduleName: "a/b" }, { moduleName: undefined },
		{ profileModuleId: "12" }, { moduleConfig: null }, { moduleConfig: "x" }
	]) {
		const answer = await load({ profileModuleId: 12, moduleName: "clock", moduleConfig: {}, ...wrong });
		assert.equal(answer.error, "invalidInput", JSON.stringify(wrong));
	}
	assert.deepEqual(loaded, []);
});

test("a new version is loaded and the page opened again", async () => {
	const reload = async (moduleName) => {
		broker.publish("smartmirror/core/command/module-reload", { requestId: `r${++version}`, moduleName });
		await settle();
		return broker.payloads("smartmirror/core/result/module-reload").at(-1);
	};
	assert.equal((await reload("MMM-Mail")).status, "done");
	assert.deepEqual([loaded, events()], [["-MMM-Mail", "MMM-Mail"], ["RELOAD"]]);
	loaded.length = shown.length = 0;
	assert.equal((await reload("MMM-Nobody-Has")).status, "done");
	assert.deepEqual([loaded, events()], [["-MMM-Nobody-Has"], []]);
	assert.equal((await reload("../x")).error, "invalidInput");
});

test("a module nobody has any more is unloaded", () => {
	write(PAGES, [aModule(1), aModule(3)]);
	ready();
	assert.deepEqual(loaded, ["-MMM-Mail"]);
});

// --- preview -------------------------------------------------------------------

const EDITED = { layout: [{ profileModuleId: 12, position: "top_left" }], scene: { name: "Morning", time: "06:00–09:00" } };

test("workflow preview", () => {
	replay(broker, "preview", "");
	assert.deepEqual(shown.map((s) => [s.event, s.layout]), [
		["PROFILE_PREVIEW", [place(12)]], ["PROFILE_STATE", [place(1)]]
	]);
	assert.equal(shown[0].scene.name, "Morning");
});

test("a forgotten preview ends by itself, every change starts the time again", () => {
	preview(EDITED);
	wait(PREVIEW_TIMEOUT_S - 1);
	preview(EDITED);
	wait(PREVIEW_TIMEOUT_S - 1);
	assert.deepEqual(events(), ["PROFILE_PREVIEW", "PROFILE_PREVIEW"]);
	wait(1);
	assert.equal(events().at(-1), "PROFILE_STATE");
	const { length } = shown;
	preview({ exit: true });
	assert.equal(shown.length, length);
});

test("the preview stays when somebody comes, and is shown to an opened page", () => {
	preview(EDITED);
	comes(2);
	manager.io.listeners("connection")[0](new EventEmitter());
	assert.deepEqual(new Set(events()), new Set(["PROFILE_PREVIEW", "MESSAGES"]));
	assert.deepEqual(broker.payloads(TOPICS.state).at(-1), { mode: "user", profileId: 2 });
	preview({ exit: true });
	assert.deepEqual(shown.at(-1).layout, [place(2)]);
});

test("a wrong preview changes nothing", () => {
	preview(EDITED);
	preview({ layout: "x" });
	preview({});
	assert.deepEqual(events(), ["PROFILE_PREVIEW"]);
});
