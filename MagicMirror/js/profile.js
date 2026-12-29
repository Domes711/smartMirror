/**
 * ProfileManager: connects who is at the mirror (profile_state.js), what is
 * shown (layout.js) and messages for people (messages.js) with the other
 * features (bus.js) and with the browser (socket.io, main.js).
 *
 * To the browser:
 *   PROFILE_STATE { mode, profileId, name, isKnown, layout }
 *   PROFILE_PREVIEW { layout, scene }    a scene that is being edited
 *   MODULE_HOT_LOAD { moduleName, moduleId, moduleConfig }
 *   RELOAD                               open the page again
 *   MESSAGES [{ messageId, text }]       for the person at the mirror
 * From the browser:
 *   MESSAGES_DRAWN [messageId]           these are really on the mirror
 * A layout is a list of { id, position }.
 */

const Log = require("logger");
const { Bus, BusError, TOPICS } = require("./bus");
const { Layout } = require("./layout");
const { Messages } = require("./messages");
const { ProfileState } = require("./profile_state");

// The editor sends the preview after every change. When it disappears without
// ending it, the mirror must not stay like that.
const PREVIEW_TIMEOUT_S = 90;
// Scenes start and end on a whole minute, also when nothing else happens.
const SCENE_CHECK_S = 10;
// The name becomes a path to a folder.
const MODULE_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;

class ProfileManager {
	/**
	 * @param {object} io socket.io
	 * @param {object} core
	 * @param {object[]} core.modules the modules of the running mirror
	 * @param {Function} core.loadModule async (name), starts its node_helper or throws
	 * @param {Function} core.unloadModule async (name), stops it and forgets its code
	 * @param {Bus} bus replaced in tests
	 */
	constructor (io, { modules, loadModule, unloadModule }, bus = new Bus()) {
		this.io = io;
		this.bus = bus;
		this.layout = new Layout(modules);
		this.state = new ProfileState(() => this._changed());
		this.messages = new Messages((list) => this.io.emit("MESSAGES", list));
		this._messagesFor = null;	// profileId
		this._modules = modules;
		this._loadModule = loadModule;
		this._unloadModule = unloadModule;
		this._layoutVersion = null;
		this._preview = null;	// what the browser shows instead of the scene
		this._previewTimer = null;

		bus.on(TOPICS.config, ({ dimTimeoutS }) => this.state.setDimTimeout(dimTimeoutS));
		bus.on(TOPICS.profiles, ({ profiles }) => this.state.setProfiles(Array.isArray(profiles) ? profiles : []));
		bus.on(TOPICS.presence, ({ present }) => this.state.setPresent(present === true));
		bus.on(TOPICS.recognition, ({ profileId }) => this.state.recognized(profileId ?? null));
		bus.on(TOPICS.scenes, ({ layoutVersion }) => this._newLayout(layoutVersion));
		bus.onCommand("active", ({ active }) => {
			if (typeof active !== "boolean") throw new BusError("invalidInput");
			this.state.setActive(active);
		});
		bus.onCommand("preview", (payload) => this._setPreview(payload));
		bus.onCommand("message", (payload) => this._showMessage(payload));
		bus.onCommand("message-hide", ({ messageId }) => this.messages.hide(messageId));
		bus.onCommand("module-reload", (payload) => this._reloadModule(payload));
		bus.onCommand("module-load", (payload) => this._addModule(payload));
	}

	start () {
		this.layout.load();
		this._report();
		this.bus.start();
		// The page was opened again, or the mirror was restarted under it.
		this.io.on("connection", (socket) => {
			socket.on("MESSAGES_DRAWN", (messageIds) => this.messages.drawn(messageIds));
			this._showInBrowser();
			this.io.emit("MESSAGES", this.messages.list());
		});
		this._sceneTimer = setInterval(() => this._checkScene(), SCENE_CHECK_S * 1000);
	}

	stop () {
		clearInterval(this._sceneTimer);
		clearTimeout(this._previewTimer);
		this.messages.stop();
		this.state.stop();
		this.bus.stop();
	}

	_changed () {
		Log.info(`[Profile] ${this.state.mode}, profile ${this.state.profileId}`);
		// During dimming the person can still come back, the message stays.
		if (this.state.profileId !== this._messagesFor) this.messages.hideAll();
		else if (this.state.mode !== "user") this.messages.hideNotDrawn();
		this._report();
		this._showInBrowser();
	}

	_report () {
		const { mode, profileId } = this.state;
		const text = `${mode} ${profileId}`;
		// A new name changes only the picture.
		if (text === this._reported) return;
		this._reported = text;
		this.bus.state({ mode, profileId });
	}

	// --- browser -----------------------------------------------------------------

	_showInBrowser () {
		if (this._preview) {
			this.io.emit("PROFILE_PREVIEW", this._preview);
			return;
		}
		const { mode, profileId, profile, defaultProfileId } = this.state;
		const layout = this._places();
		this._shownPlaces = JSON.stringify(layout);
		this.io.emit("PROFILE_STATE", {
			mode,
			profileId,
			name: profile ? profile.name : "",
			isKnown: profileId !== null && profileId !== defaultProfileId,
			layout
		});
	}

	_places () {
		return this.layout.placesFor(this.state.profileId, this.state.defaultProfileId);
	}

	_checkScene () {
		if (!this._preview && JSON.stringify(this._places()) !== this._shownPlaces) this._showInBrowser();
	}

	/** The result is sent when the person could really see it. */
	async _showMessage ({ messageId, profileId, message, remainingS }) {
		if (!Number.isInteger(messageId) || typeof message !== "string" || !message || !(remainingS > 0)) {
			throw new BusError("invalidInput");
		}
		if (this.state.mode !== "user" || this.state.profileId !== profileId) throw new BusError("notShown");
		this._messagesFor = profileId;
		await this.messages.show(messageId, message, remainingS);
	}

	// --- scenes ------------------------------------------------------------------

	/** The files are ready. The version comes again after every reconnect. */
	_newLayout (version) {
		if (version === this._layoutVersion) return;
		this._layoutVersion = version;
		Log.info(`[Profile] layout ${version}`);
		const before = this._moduleNames();
		// After RELOAD the browser connects again and gets everything.
		if (this.layout.load()) this.io.emit("RELOAD");
		else this._showInBrowser();
		// The folder may be deleted or replaced now.
		const now = this._moduleNames();
		for (const name of before) if (!now.has(name)) this._unloadModule(name);
	}

	_moduleNames () {
		return new Set(this._modules.map((m) => m.module));
	}

	/** A new version of the module is on the disk. */
	async _reloadModule ({ moduleName }) {
		if (typeof moduleName !== "string" || !MODULE_NAME.test(moduleName)) throw new BusError("invalidInput");
		await this._unloadModule(moduleName);
		if (!this._moduleNames().has(moduleName)) return;	// loaded when somebody adds it
		try {
			await this._loadModule(moduleName);
		} finally {
			this.io.emit("RELOAD");
		}
	}

	/** Without a restart. When it fails, `scenes` restarts the mirror. */
	async _addModule ({ profileModuleId, moduleName, moduleConfig }) {
		if (!Number.isInteger(profileModuleId) || typeof moduleName !== "string" || !MODULE_NAME.test(moduleName)
			|| moduleConfig === null || typeof moduleConfig !== "object") {
			throw new BusError("invalidInput");
		}
		await this._loadModule(moduleName);
		const id = String(profileModuleId);
		switch (this.layout.add({ id, module: moduleName, config: moduleConfig })) {
			case "new":
				this.io.emit("MODULE_HOT_LOAD", { moduleName, moduleId: id, moduleConfig });
				break;
			case "changed":
				this.io.emit("RELOAD");
				break;
			default:	// the mirror started with it
		}
	}

	_setPreview ({ exit, layout, scene }) {
		if (exit !== true && !Array.isArray(layout)) throw new BusError("invalidInput");
		clearTimeout(this._previewTimer);
		if (exit === true) {
			this._endPreview();
			return;
		}
		this._preview = {
			layout: layout.map((m) => ({ id: String(m?.profileModuleId), position: m?.position })),
			scene: scene || null
		};
		this._previewTimer = setTimeout(() => this._endPreview(), PREVIEW_TIMEOUT_S * 1000);
		this._showInBrowser();
	}

	_endPreview () {
		if (!this._preview) return;
		this._preview = null;
		this._showInBrowser();
	}
}

module.exports = ProfileManager;
module.exports.PREVIEW_TIMEOUT_S = PREVIEW_TIMEOUT_S;
