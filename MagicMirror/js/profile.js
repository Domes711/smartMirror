/**
 * ProfileManager: connects who is at the mirror (profile_state.js) with the
 * other features (bus.js) and with the browser (socket.io, main.js).
 *
 * To the browser:
 *   PROFILE_STATE { mode, profileId, name, isKnown, layout }
 */

const path = require("node:path");
const Log = require("logger");
const cronParser = require("cron-parser");
const { Bus, BusError, TOPICS } = require("./bus");
const { ProfileState } = require("./profile_state");

// The key of the default profile in files made by the old version. Step 16
// replaces them with files that have numbers.
const OLD_DEFAULT_KEY = "default";

class ProfileManager {
	constructor (io, bus = new Bus()) {
		this.io = io;
		this.bus = bus;
		this.pages = null;
		this.state = new ProfileState(() => this._changed());

		bus.on(TOPICS.config, ({ dimTimeoutS }) => this.state.setDimTimeout(dimTimeoutS));
		bus.on(TOPICS.profiles, ({ profiles }) => this.state.setProfiles(Array.isArray(profiles) ? profiles : []));
		bus.on(TOPICS.presence, ({ present }) => this.state.setPresent(present === true));
		bus.on(TOPICS.recognition, ({ profileId }) => this.state.recognized(profileId ?? null));
		bus.onCommand("active", ({ active }) => {
			if (typeof active !== "boolean") throw new BusError("invalidInput");
			this.state.setActive(active);
		});
	}

	start () {
		this._loadPages();
		this._report();
		this.bus.start();
		// The page was opened again, or the mirror was restarted under it.
		this.io.on("connection", () => this._showInBrowser());
	}

	stop () {
		this.state.stop();
		this.bus.stop();
	}

	_changed () {
		Log.info(`[Profile] ${this.state.mode}, profile ${this.state.profileId}`);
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

	_showInBrowser () {
		const { mode, profileId, profile, defaultProfileId } = this.state;
		this.io.emit("PROFILE_STATE", {
			mode,
			profileId,
			name: profile ? profile.name : "",
			isKnown: profileId !== null && profileId !== defaultProfileId,
			layout: this._resolveLayout()
		});
	}

	// --- layout ------------------------------------------------------------------

	_loadPages () {
		const file = path.resolve(global.root_path, "config", "pages.js");
		try {
			delete require.cache[require.resolve(file)];
			this.pages = require(file);
		} catch (error) {
			Log.warn("[Profile] config/pages.js cannot be used:", error.message);
			this.pages = null;
		}
	}

	/** Modules and their places: the active scene, otherwise the default one. */
	_resolveLayout () {
		if (!this.pages) return [];
		const defaults = this.pages.defaults || {};
		const { profileId } = this.state;
		const key = profileId !== null && (this.pages[profileId] || defaults[profileId])
			? String(profileId)
			: OLD_DEFAULT_KEY;
		const scene = this._activeScene(this.pages[key] || {}, new Date());
		const layout = scene ? scene.layout : defaults[key];
		return Array.isArray(layout) ? layout : [];
	}

	/** Of the scenes that have started and not ended yet, the latest one. */
	_activeScene (scenes, now) {
		let latest = null;
		let latestStart = -Infinity;
		for (const [name, scene] of Object.entries(scenes)) {
			if (!scene || !scene.from || !scene.to) continue;
			try {
				const last = (cron) => cronParser.parseExpression(cron, { currentDate: now }).prev().getTime();
				const start = last(scene.from);
				if (start > last(scene.to) && start > latestStart) {
					latest = scene;
					latestStart = start;
				}
			} catch (error) {
				Log.warn(`[Profile] scene ${name} has a wrong time:`, error.message);
			}
		}
		return latest;
	}
}

module.exports = ProfileManager;
