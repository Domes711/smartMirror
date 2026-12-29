/**
 * Messages for people that are on the mirror now. How long one still has to be
 * visible is counted by the feature `data`, here it is only shown and hidden.
 *
 * The browser always gets the whole list and answers which messages it has
 * really drawn. A page opened again gets the same list.
 */

const { BusError } = require("./bus");

// When the browser does not answer, nobody could see the message.
const DRAW_TIMEOUT_S = 5;
// A longer timer would end at once.
const MAX_TIMER_MS = 2 ** 31 - 1;

class Messages {
	/** @param {Function} draw called with [{ messageId, text }] after every change */
	constructor (draw) {
		this._draw = draw;
		this._shown = new Map();	// messageId -> { text, remainingS, timer, confirm, refuse }
	}

	list () {
		return [...this._shown].map(([messageId, { text }]) => ({ messageId, text }));
	}

	/** Resolves when the message is drawn, otherwise throws notShown. */
	show (messageId, text, remainingS) {
		this._remove(messageId);	// sent again with a new time
		return new Promise((resolve, reject) => {
			this._shown.set(messageId, {
				text,
				remainingS,
				timer: setTimeout(() => this.hide(messageId), DRAW_TIMEOUT_S * 1000),
				confirm: resolve,
				refuse: () => reject(new BusError("notShown"))
			});
			this._draw(this.list());
		});
	}

	/** The browser has drawn these. The time runs from the first answer. */
	drawn (messageIds) {
		if (!Array.isArray(messageIds)) return;
		for (const messageId of messageIds) {
			const message = this._shown.get(messageId);
			if (!message || !message.confirm) continue;
			clearTimeout(message.timer);
			message.timer = setTimeout(() => this.hide(messageId), Math.min(message.remainingS * 1000, MAX_TIMER_MS));
			message.confirm();
			message.confirm = null;
		}
	}

	hide (messageId) {
		if (this._remove(messageId)) this._draw(this.list());
	}

	/** The person walked away before some of them were drawn. */
	hideNotDrawn () {
		this._hideThose((message) => message.confirm);
	}

	hideAll () {
		this._hideThose(() => true);
	}

	stop () {
		for (const messageId of [...this._shown.keys()]) this._remove(messageId);
	}

	_hideThose (condition) {
		const ids = [...this._shown].filter(([, message]) => condition(message)).map(([messageId]) => messageId);
		for (const messageId of ids) this._remove(messageId);
		if (ids.length > 0) this._draw(this.list());
	}

	_remove (messageId) {
		const message = this._shown.get(messageId);
		if (!message) return false;
		clearTimeout(message.timer);
		this._shown.delete(messageId);
		if (message.confirm) message.refuse();
		return true;
	}
}

module.exports = { Messages, DRAW_TIMEOUT_S };
