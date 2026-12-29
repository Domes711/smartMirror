/**
 * What the mirror shows, read from the files the feature `scenes` prepares:
 * config/pages.js (scenes and places) and config/modules.js (the modules).
 */

const path = require("node:path");
const Log = require("logger");
const cronParser = require("cron-parser");
const Utils = require("./utils");

/** Everything the browser builds a module from, as a text to compare. */
const description = ({ module, placement, config }) => JSON.stringify([module, placement || "region", config]);

class Layout {
	/** @param {object[]} modules global.config.modules, the browser gets it when it opens the page */
	constructor (modules) {
		this._modules = modules;
		this._pages = {};
	}

	/**
	 * Read the files again.
	 * @returns {boolean} whether an open page has a module that was changed or
	 * removed, so it has to be opened again. New modules are added without it.
	 */
	load () {
		this._pages = this._readPages();
		const modules = Utils.loadModulesFile();
		if (!modules) return false;	// better the old ones than none
		const byId = new Map(modules.map((m) => [m.id, description(m)]));
		const isOld = this._modules.some((m) => byId.get(m.id) !== description(m));
		// The same array, the web server holds it too.
		this._modules.splice(0, this._modules.length, ...modules);
		return isOld;
	}

	/**
	 * A module that was just loaded, before the files are read again.
	 * @returns {string} "new", "same", or "changed" when the id had another one
	 */
	add (module) {
		const index = this._modules.findIndex((m) => m.id === module.id);
		if (index === -1) {
			this._modules.push(module);
			return "new";
		}
		if (description(this._modules[index]) === description(module)) return "same";
		this._modules[index] = module;
		return "changed";
	}

	/**
	 * Modules and their places: the active scene, otherwise the default one. A
	 * profile without any scenes is shown those of the default profile.
	 */
	placesFor (profileId, defaultProfileId, now = new Date()) {
		const defaults = this._pages.defaults || {};
		const key = this._pages[profileId] ? profileId : defaultProfileId;
		const scene = this._activeScene(this._pages[key] || {}, now);
		const places = scene ? scene.layout : defaults[key];
		return Array.isArray(places) ? places : [];
	}

	/** Of the scenes that have started and not ended yet, the latest one. */
	_activeScene (scenes, now) {
		let latest = null;
		let latestStart = -Infinity;
		for (const [id, scene] of Object.entries(scenes)) {
			if (!scene || !scene.from || !scene.to) continue;
			try {
				const last = (cron) => cronParser.parseExpression(cron, { currentDate: now }).prev().getTime();
				const start = last(scene.from);
				if (start > last(scene.to) && start > latestStart) {
					latest = scene;
					latestStart = start;
				}
			} catch (error) {
				Log.warn(`[Layout] scene ${id} has a wrong time:`, error.message);
			}
		}
		return latest;
	}

	_readPages () {
		const file = path.resolve(global.root_path, "config", "pages.js");
		try {
			delete require.cache[require.resolve(file)];
			return require(file) || {};
		} catch (error) {
			Log.warn("[Layout] config/pages.js cannot be used:", error.message);
			return this._pages;
		}
	}
}

module.exports = { Layout };
