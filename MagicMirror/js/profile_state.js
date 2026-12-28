/**
 * Whom the mirror shows. No messages, no files, no browser.
 *
 *     asleep ── somebody comes ──> scanning ── recognized or not ──> user
 *       ^                             │                              │  ^
 *       │                             └──── leaves ────> dimming <───┘  │
 *       └───────────── dimTimeoutS ───────────────────────┘ └─ is back ─┘
 */

const DEFAULT_DIM_TIMEOUT_S = 30;
// The camera says within 5 s whom it sees. When it does not run, or the mirror
// was restarted with somebody in front of it, no answer comes at all.
const SCAN_TIMEOUT_S = 8;

class ProfileState {
	/** @param {Function} onChange called after every change */
	constructor (onChange) {
		this.mode = "asleep";
		this.profileId = null;
		this._onChange = onChange;
		this._present = false;
		this._profiles = [];
		this._dimTimeoutS = DEFAULT_DIM_TIMEOUT_S;
		this._timer = null;
	}

	get defaultProfileId () {
		const profile = this._profiles.find((p) => p.isDefault);
		return profile ? profile.profileId : null;
	}

	/** The profile that is shown, null while nobody is. */
	get profile () {
		return this._profiles.find((p) => p.profileId === this.profileId) || null;
	}

	// --- what the others say -------------------------------------------------

	setProfiles (profiles) {
		const before = this.profile;
		this._profiles = profiles;
		if (this.profileId !== null && !this.profile) {
			this._show(this.mode, this.defaultProfileId);	// deleted meanwhile
		} else if (before && before.name !== this.profile.name) {
			this._onChange();
		}
	}

	setDimTimeout (seconds) {
		if (typeof seconds === "number" && seconds > 0) this._dimTimeoutS = seconds;
	}

	setPresent (present) {
		// The same again comes after every restart of the broker.
		if (present === this._present) return;
		this._present = present;
		if (present) this._somebodyCame();
		else this._everybodyLeft();
	}

	/** @param {number|null} profileId null is somebody the camera does not know */
	recognized (profileId) {
		// The camera recognizes people in dev mode too, that must not wake the
		// mirror. During dimming it can only be a late answer.
		if (this.mode !== "scanning" && this.mode !== "user") return;
		const known = this._profiles.some((p) => p.profileId === profileId);
		if (this.mode === "scanning") this._stopTimer();
		this._show("user", known ? profileId : this.defaultProfileId);
	}

	/** Woken or put to sleep from the app. */
	setActive (active) {
		this._stopTimer();
		if (!active) {
			this._show("asleep", null);
			return;
		}
		this._show("user", this.profileId ?? this.defaultProfileId);
		// Not dimmed, somebody is probably looking from the distance.
		if (!this._present) this._startTimer(this._dimTimeoutS, () => this._show("asleep", null));
	}

	// --- inside ----------------------------------------------------------------

	_somebodyCame () {
		this._stopTimer();
		switch (this.mode) {
			case "asleep":
				this._scan();
				break;
			case "dimming":
				if (this.profileId === null) this._scan();
				else this._show("user", this.profileId);
				break;
			default:	// woken from the app, the camera will say who it is
		}
	}

	_scan () {
		this._show("scanning", null);
		this._startTimer(SCAN_TIMEOUT_S, () => this.recognized(null));
	}

	_everybodyLeft () {
		if (this.mode === "asleep") return;
		this._stopTimer();
		this._show("dimming", this.profileId);
		this._startTimer(this._dimTimeoutS, () => this._show("asleep", null));
	}

	_show (mode, profileId) {
		if (mode === this.mode && profileId === this.profileId) return;
		this.mode = mode;
		this.profileId = profileId;
		this._onChange();
	}

	_startTimer (seconds, then) {
		this._timer = setTimeout(() => {
			this._timer = null;
			then();
		}, seconds * 1000);
	}

	_stopTimer () {
		clearTimeout(this._timer);
		this._timer = null;
	}

	stop () {
		this._stopTimer();
	}
}

module.exports = { ProfileState, DEFAULT_DIM_TIMEOUT_S, SCAN_TIMEOUT_S };
