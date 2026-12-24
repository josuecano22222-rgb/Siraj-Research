/* Requests to the bench that a page makes by itself.
 *
 * frappe.call opens a dialog for every failure and waits without a limit. That is
 * right for an action of the user, and wrong where a local alternative takes over.
 */
(() => {
	'use strict';

	/** The answer of a method, like frappe.xcall. Throws if it fails or takes too long. */
	async function ask(method, args, { post = false, seconds = 10 } = {}) {
		const given = Object.entries(args || {}).filter(([, value]) => value !== null && value !== undefined);
		const parameters = new URLSearchParams(given);
		const url = `/api/method/${method}`;
		const response = await fetch(post ? url : `${url}?${parameters}`, {
			method: post ? 'POST' : 'GET',
			body: post ? parameters : undefined,
			headers: { Accept: 'application/json', ...(post ? { 'X-Frappe-CSRF-Token': frappe.csrf_token } : {}) },
			signal: AbortSignal.timeout(seconds * 1000),
		});
		if (!response.ok) throw new Error(`HTTP ${response.status}`);
		return (await response.json()).message;
	}

	window.SirajServer = { ask };
})();
