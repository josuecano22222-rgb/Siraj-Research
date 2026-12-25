/* SIRAJ floating onboarding panel + guided field tour.
 *
 * One reusable component, two surfaces:
 *
 *   1. a non-blocking checklist fixed to the bottom-right of a workspace;
 *   2. a guided tour that dims the desk, highlights one field and shows a
 *      Back / Next card next to it.
 *
 * The component is a presentation layer only. Task names, descriptions,
 * optional flags, completion rules and tour steps are read from the standard
 * `Module Onboarding` / `Onboarding Step` / `Form Tour` records through
 * `siraj_research.api.onboarding`. Another project can reuse it:
 *
 *   SirajOnboarding.start({
 *     onboarding: "Stock Setup",
 *     workspace: "stock",
 *     heading: "Let's set up Stock",
 *     intro: "Five short steps.",
 *   });
 *
 * `SIRAJ_ONBOARDING_CONFIG` in siraj-onboarding-config.js starts SIRAJ's own.
 * The panel never starts a tour on load and never writes onboarding progress
 * itself: completion goes through Frappe's `update_onboarding_step`, which
 * keeps the derived rules, permissions and telemetry in one place.
 */
(function () {
	if (typeof window === "undefined" || window.SirajOnboarding) {
		return;
	}

	// Unicode glyphs, not inline SVG: tests/test_no_inline_svg.py forbids inline
	// SVG in production assets. Every glyph is decorative and aria-hidden.
	const GLYPHS = {
		check: "\u2713",
		circle: "\u25cb",
		skip: "\u2013",
		close: "\u00d7",
		chevron_down: "\u25be",
		chevron_up: "\u25b4",
		arrow_right: "\u2192",
		sparkle: "\u2726",
	};

	// Literal `t(...)` calls are intentional: the translation audit reads
	// these strings. Values evaluated at load time are already translated.
	const DEFAULT_LABELS = {
		eyebrow: t("Getting started"),
		start: t("Start Step"),
		optional: t("Optional"),
		view_only: t("View only"),
		skipped: t("Skipped"),
		not_started: t("Not started"),
		skip_all: t("Skip all"),
		hide_day: t("Hide for a day"),
		hide_title: t("Hide this checklist for 24 hours"),
		close: t("Close"),
		collapse: t("Collapse checklist"),
		expand: t("Expand checklist"),
		step: t("Step {0} of {1}"),
		count: t("{0} of {1} required steps"),
		percent: t("{0}%"),
		back: t("Back"),
		next: t("Next"),
		done: t("Done"),
		save_finish: t("Save & finish"),
		close_tour: t("Close tour"),
		skip_confirm: t(
			"Skip all remaining steps? Progress is shared by everyone on this site, so the checklist will be marked done for all users. Records are not changed."
		),
		hidden: t("Checklist hidden for a day."),
		complete: t("Setup complete."),
		tour_unavailable: t("This guided tour has no fields on this form."),
		error: t("Could not update the checklist. Please try again."),
	};

	function t(text, values) {
		if (typeof window.__ === "function") {
			return window.__(text, values);
		}
		let out = String(text == null ? "" : text);
		(values || []).forEach((value, index) => {
			out = out.replace(`{${index}}`, value);
		});
		return out;
	}

	function icon(name) {
		const span = document.createElement("span");
		span.className = "siraj-onboarding-icon";
		span.setAttribute("aria-hidden", "true");
		span.textContent = GLYPHS[name] || "";
		return span;
	}

	function node(tag, className, text) {
		const element = document.createElement(tag);
		if (className) element.className = className;
		if (text != null) element.textContent = text;
		return element;
	}

	function sleep(ms) {
		return new Promise((resolve) => setTimeout(resolve, ms));
	}

	function slug(value) {
		if (window.frappe?.router?.slug) {
			return window.frappe.router.slug(value || "");
		}
		return String(value || "")
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, "-")
			.replace(/^-|-$/g, "");
	}

	function is_done(step) {
		return Boolean(step && (step.is_complete || step.is_skipped));
	}

	function progress(steps) {
		const rows = steps || [];
		const required = rows.filter((step) => !step.is_optional);
		const counted = required.length ? required : rows;
		const total = counted.length;
		const done = counted.filter(is_done).length;
		return {
			total,
			done,
			percent: total ? Math.round((done / total) * 100) : 100,
			optional: rows.filter((step) => step.is_optional).length,
		};
	}

	function next_step(steps) {
		return (steps || []).find((step) => !is_done(step) && step.can_action !== 0) || null;
	}

	function store_get(key) {
		try {
			return window.localStorage.getItem(key);
		} catch (error) {
			return null;
		}
	}

	function store_set(key, value) {
		try {
			window.localStorage.setItem(key, value);
		} catch (error) {
			/* private mode: the panel simply does not remember */
		}
	}

	function session_get(key) {
		try {
			return window.sessionStorage.getItem(key);
		} catch (error) {
			return null;
		}
	}

	function session_set(key, value) {
		try {
			window.sessionStorage.setItem(key, value);
		} catch (error) {
			/* private mode */
		}
	}

	function current_user() {
		return window.frappe?.session?.user || "guest";
	}

	function notify(message, indicator = "blue") {
		if (window.frappe?.show_alert) {
			window.frappe.show_alert({ message, indicator });
		}
	}

	function show_error(error) {
		const message = error?.message || t(DEFAULT_LABELS.error);
		if (window.frappe?.msgprint) {
			window.frappe.msgprint({ title: t("Onboarding"), message, indicator: "red" });
		} else if (window.console) {
			window.console.error(message);
		}
	}

	class SirajOnboardingTour {
		constructor(frm, tour, options) {
			this.frm = frm;
			this.tour = tour || {};
			this.options = options || {};
			this.steps = [];
			this.index = 0;
			this.token = 0;
			this.root = null;
			this.highlight = null;
			this.card = null;
			this.closed = false;
			this.on_key = this.on_key.bind(this);
			this.on_reposition = this.reposition.bind(this);
			this.route_handler = () => this.close("route");
		}

		start() {
			if (!this.frm || !Array.isArray(this.tour.steps) || !this.tour.steps.length) {
				this.missing();
				return;
			}
			try {
				this.frm.layout?.sections?.forEach((section) => section.collapse?.(false));
			} catch (error) {
				/* a form without the usual layout still gets the first step */
			}
			this.build_steps();
			if (!this.steps.length) {
				this.missing();
				return;
			}
			this.mount();
			this.go(0);
		}

		missing() {
			if (window.frappe?.msgprint) {
				window.frappe.msgprint(t(DEFAULT_LABELS.tour_unavailable));
			}
			this.close("missing");
		}

		find(fieldname) {
			if (!fieldname) return null;
			let field = null;
			if (this.frm?.get_field) {
				try {
					field = this.frm.get_field(fieldname);
				} catch (error) {
					field = null;
				}
			}
			let wrapper = field?.wrapper;
			if (wrapper?.jquery) wrapper = wrapper[0];
			if (Array.isArray(wrapper)) wrapper = wrapper[0];
			if (!wrapper && typeof document !== "undefined") {
				wrapper = document.querySelector(`.frappe-control[data-fieldname="${fieldname}"]`);
			}
			if (!wrapper) return null;
			return { field, wrapper, tab: field?.tab || null };
		}

		build_steps() {
			this.steps = [];
			this.tour.steps.forEach((row) => {
				const found = this.find(row.fieldname);
				if (found?.wrapper) {
					this.steps.push({ row, ...found });
				}
			});
		}

		mount() {
			this.root = node("div", "siraj-tour");
			this.root.setAttribute("data-tour", this.tour.name || "");
			this.highlight = node("div", "siraj-tour-highlight");
			this.card = node("div", "siraj-tour-card");
			this.card.setAttribute("role", "dialog");
			this.card.setAttribute("aria-modal", "false");
			this.root.append(this.highlight, this.card);
			document.body.append(this.root);
			document.addEventListener("keydown", this.on_key, true);
			window.addEventListener("resize", this.on_reposition);
			document.addEventListener("scroll", this.on_reposition, true);
			window.frappe?.router?.on?.("change", this.route_handler);
		}

		async go(index) {
			if (index < 0 || index >= this.steps.length) return;
			const token = ++this.token;
			const step = this.steps[index];
			try {
				if (step.tab && !step.tab.is_active?.()) {
					step.tab.set_active?.();
				}
				this.frm.layout?.sections?.forEach((section) => section.collapse?.(false));
			} catch (error) {
				/* keep the step on whatever is visible */
			}
			await sleep(120);
			if (token !== this.token || this.closed) return;
			try {
				step.wrapper.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
			} catch (error) {
				/* jsdom and old browsers */
			}
			await sleep(240);
			if (token !== this.token || this.closed) return;
			this.index = index;
			this.render();
		}

		render() {
			if (!this.card || this.closed) return;
			const step = this.steps[this.index];
			if (!step) return;
			const row = step.row;
			const last = this.index === this.steps.length - 1;
			this.card.replaceChildren();

			const close = node("button", "siraj-tour-close");
			close.type = "button";
			close.setAttribute("aria-label", t(DEFAULT_LABELS.close_tour));
			close.title = t(DEFAULT_LABELS.close_tour);
			close.append(icon("close"));
			close.addEventListener("click", () => this.close("dismiss"));

			const title = node("h3", "siraj-tour-title", t(row.title));
			const description = node("p", "siraj-tour-description", t(row.description || ""));
			description.style.whiteSpace = "pre-line";

			const dots = node("div", "siraj-tour-dots");
			dots.setAttribute("aria-hidden", "true");
			this.steps.forEach((_, index) => {
				const dot = node("span", "siraj-tour-dot");
				if (index === this.index) dot.classList.add("is-active");
				dots.append(dot);
			});

			const count = node(
				"span",
				"siraj-tour-count",
				t(DEFAULT_LABELS.step, [this.index + 1, this.steps.length])
			);

			const back = node("button", "siraj-tour-button is-subtle", t(DEFAULT_LABELS.back));
			back.type = "button";
			back.disabled = this.index === 0;
			back.addEventListener("click", () => this.go(this.index - 1));

			const next = node("button", "siraj-tour-button is-primary");
			next.type = "button";
			const dirty = Boolean(this.frm?.is_dirty?.());
			next.textContent = last
				? dirty && this.tour.save_on_complete
					? t(DEFAULT_LABELS.save_finish)
					: t(DEFAULT_LABELS.done)
				: t(DEFAULT_LABELS.next);
			next.addEventListener("click", () => this.next());

			const footer = node("div", "siraj-tour-footer");
			const meta = node("div", "siraj-tour-meta");
			meta.append(dots, count);
			const actions = node("div", "siraj-tour-actions");
			actions.append(back, next);
			footer.append(meta, actions);

			this.card.append(close, title, description, footer);
			this.reposition();
		}

		next() {
			if (this.index < this.steps.length - 1) {
				this.go(this.index + 1);
				return;
			}
			if (this.tour.save_on_complete && this.frm?.is_dirty?.()) {
				this.close("save");
				try {
					const saved = this.frm.save?.();
					saved?.catch?.(() => {});
				} catch (error) {
					show_error(error);
				}
				return;
			}
			this.close("done");
		}

		reposition() {
			if (!this.highlight || !this.card || this.closed) return;
			const step = this.steps[this.index];
			if (!step) return;
			const rect = step.wrapper.getBoundingClientRect?.();
			if (!rect) return;
			const pad = 8;
			const width = window.innerWidth || 1024;
			const height = window.innerHeight || 768;
			const left = Math.max(4, rect.left - pad);
			const top = Math.max(4, rect.top - pad);
			const w = Math.max(0, rect.width + pad * 2);
			const h = Math.max(0, rect.height + pad * 2);
			this.highlight.style.left = `${left}px`;
			this.highlight.style.top = `${top}px`;
			this.highlight.style.width = `${w}px`;
			this.highlight.style.height = `${h}px`;

			this.card.style.width = "";
			this.card.style.left = "12px";
			this.card.style.right = "auto";
			this.card.style.top = "12px";
			const card_width = this.card.offsetWidth || 340;
			const card_height = this.card.offsetHeight || 220;
			const gap = 12;
			if (width <= 640) {
				this.card.style.left = "12px";
				this.card.style.right = "12px";
				this.card.style.width = "auto";
				const below = rect.bottom + gap;
				this.card.style.top = `${Math.min(Math.max(12, below), Math.max(12, height - card_height - 12))}px`;
				return;
			}

			let card_left = rect.right + gap;
			if (card_left + card_width > width - 12) {
				card_left = rect.left - card_width - gap;
			}
			if (card_left < 12) {
				card_left = Math.min(Math.max(12, rect.left), Math.max(12, width - card_width - 12));
			}
			const card_top = Math.min(Math.max(12, rect.top + rect.height / 2 - card_height / 2), Math.max(12, height - card_height - 12));
			this.card.style.left = `${card_left}px`;
			this.card.style.top = `${card_top}px`;
		}

		on_key(event) {
			if (this.closed) return;
			const tag = event.target?.tagName?.toLowerCase();
			const typing = tag === "input" || tag === "textarea" || tag === "select" || event.target?.isContentEditable;
			if (event.key === "Escape") {
				event.preventDefault();
				this.close("dismiss");
				return;
			}
			if (typing) return;
			if (event.key === "ArrowRight") {
				event.preventDefault();
				this.next();
			} else if (event.key === "ArrowLeft") {
				event.preventDefault();
				this.go(this.index - 1);
			}
		}

		close(reason) {
			if (this.closed) return;
			this.closed = true;
			this.token += 1;
			document.removeEventListener("keydown", this.on_key, true);
			window.removeEventListener("resize", this.on_reposition);
			document.removeEventListener("scroll", this.on_reposition, true);
			window.frappe?.router?.off?.("change", this.route_handler);
			this.root?.remove();
			this.root = null;
			this.highlight = null;
			this.card = null;
			this.options.onClose?.(reason);
		}
	}

	class SirajOnboardingPanel {
		constructor(options) {
			this.options = options || {};
			this.labels = { ...DEFAULT_LABELS, ...(this.options.labels || {}) };
			this.data = null;
			this.root = null;
			this.pill = null;
			this.closed = false;
			this.collapsed = store_get(this.key("collapsed")) === "1";
			this.load_token = 0;
			this.return_to = null;
			this.sync_handler = () => this.sync();
		}

		key(suffix) {
			const prefix = this.options.storage_key || "siraj-onboarding";
			return `${prefix}:${suffix}:${current_user()}`;
		}

		route() {
			try {
				return window.frappe?.get_route?.() || [];
			} catch (error) {
				return [];
			}
		}

		is_workspace() {
			const slug_name = this.options.workspace;
			if (!slug_name) return true;
			const route = this.route();
			const kind = String(route[0] || "").toLowerCase();
			if (kind !== "workspace" && kind !== "workspaces") return false;
			return slug(route[1]) === slug(slug_name);
		}

		watch_route() {
			if (this._watching) return;
			this._watching = true;
			window.frappe?.router?.on?.("change", this.sync_handler);
			window.addEventListener("hashchange", this.sync_handler);
		}

		sync() {
			if (!this.is_workspace()) {
				this.remove();
				return;
			}
			if (this.hidden_for_day()) {
				this.remove();
				return;
			}
			if (this.closed) {
				this.render_pill();
				return;
			}
			this.load();
		}

		async load() {
			const token = ++this.load_token;
			let data = null;
			try {
				data = await window.frappe.xcall("siraj_research.api.onboarding.get_onboarding", {
					name: this.options.onboarding,
				});
			} catch (error) {
				show_error(error);
				return;
			}
			if (token !== this.load_token) return;
			if (!data) {
				this.remove();
				return;
			}
			this.data = data;
			if (data.is_complete) {
				this.complete_once();
				this.remove();
				return;
			}
			this.render();
		}

		hidden_for_day() {
			const until = Number(store_get(this.key("hidden_until")) || 0);
			if (!until) return false;
			if (Date.now() < until) return true;
			store_set(this.key("hidden_until"), "0");
			return false;
		}

		complete_once() {
			const key = this.key("complete");
			if (session_get(key)) return;
			session_set(key, "1");
			notify(t(this.labels.complete), "green");
		}

		render() {
			if (!this.data || this.closed) return;
			this.remove();
			const data = this.data;
			const stats = progress(data.steps);
			const next = next_step(data.steps);

			const root = node("section", "siraj-onboarding");
			root.setAttribute("role", "complementary");
			root.setAttribute("aria-label", t(this.labels.eyebrow));
			if (this.collapsed) root.classList.add("is-collapsed");

			const header = node("div", "siraj-onboarding-head");
			const copy = node("div", "siraj-onboarding-copy");
			const eyebrow = node("div", "siraj-onboarding-eyebrow", t(this.labels.eyebrow));
			const heading = node(
				"h2",
				"siraj-onboarding-title",
				this.options.heading ? t(this.options.heading) : data.title
			);
			copy.append(eyebrow, heading);
			if (this.options.intro) {
				copy.append(node("p", "siraj-onboarding-intro", t(this.options.intro)));
			}

			const controls = node("div", "siraj-onboarding-controls");
			const collapse = node("button", "siraj-onboarding-icon-button");
			collapse.type = "button";
			collapse.setAttribute("aria-expanded", String(!this.collapsed));
			collapse.setAttribute("aria-label", t(this.collapsed ? this.labels.expand : this.labels.collapse));
			collapse.title = t(this.collapsed ? this.labels.expand : this.labels.collapse);
			collapse.append(icon(this.collapsed ? "chevron_up" : "chevron_down"));
			collapse.addEventListener("click", () => this.toggle_collapsed());
			const close = node("button", "siraj-onboarding-icon-button");
			close.type = "button";
			close.setAttribute("aria-label", t(this.labels.close));
			close.title = t(this.labels.close);
			close.append(icon("close"));
			close.addEventListener("click", () => this.dismiss());
			controls.append(collapse, close);
			header.append(copy, controls);

			const meter = node("div", "siraj-onboarding-meter");
			meter.setAttribute("role", "progressbar");
			meter.setAttribute("aria-valuemin", "0");
			meter.setAttribute("aria-valuemax", "100");
			meter.setAttribute("aria-valuenow", String(stats.percent));
			const bar = node("div", "siraj-onboarding-meter-bar");
			const fill = node("div", "siraj-onboarding-meter-fill");
			fill.style.width = `${stats.percent}%`;
			bar.append(fill);
			const meta = node("div", "siraj-onboarding-meter-meta");
			meta.append(
				node("span", "", t(this.labels.count, [stats.done, stats.total])),
				node("span", "", t(this.labels.percent, [stats.percent]))
			);
			meter.append(bar, meta);

			const body = node("div", "siraj-onboarding-body");
			const list = node("ul", "siraj-onboarding-list");
			(data.steps || []).forEach((step) => list.append(this.task(step, next)));
			body.append(list);

			const footer = node("div", "siraj-onboarding-footer");
			const skip = node("button", "siraj-onboarding-link", t(this.labels.skip_all));
			skip.type = "button";
			skip.addEventListener("click", () => this.skip_all());
			const hide = node("button", "siraj-onboarding-link", t(this.labels.hide_day));
			hide.type = "button";
			hide.title = t(this.labels.hide_title);
			hide.addEventListener("click", () => this.hide_for_day());
			footer.append(skip, hide);
			body.append(footer);

			root.append(header, meter, body);
			this.root = root;
			document.body.append(root);
		}

		task(step, next) {
			const done = is_done(step);
			const recommended = next && next.name === step.name;
			const row = node("li", "siraj-onboarding-task");
			if (done) row.classList.add("is-done");
			if (step.is_skipped) row.classList.add("is-skipped");
			if (recommended) row.classList.add("is-next");

			const status = node("span", "siraj-onboarding-status");
			status.append(icon(step.is_skipped ? "skip" : step.is_complete ? "check" : "circle"));
			status.setAttribute(
				"aria-label",
				t(step.is_skipped ? this.labels.skipped : step.is_complete ? this.labels.done : this.labels.not_started)
			);
			status.setAttribute("role", "img");

			const main = node("div", "siraj-onboarding-task-main");
			const title = node("div", "siraj-onboarding-task-title");
			title.append(node("span", "", step.title || ""));
			if (step.is_optional) {
				title.append(node("span", "siraj-onboarding-badge", t(this.labels.optional)));
			}
			if (step.is_skipped) {
				title.append(node("span", "siraj-onboarding-badge is-muted", t(this.labels.skipped)));
			}
			const description = node("p", "siraj-onboarding-task-description", step.description || "");
			main.append(title, description);

			if (!done && step.can_action === 0) {
				main.append(node("div", "siraj-onboarding-task-note", t(this.labels.view_only)));
			}

			row.append(status, main);

			if (recommended) {
				const action = node("div", "siraj-onboarding-task-action");
				const start = node("button", "siraj-onboarding-start", t(this.labels.start));
				start.type = "button";
				start.append(icon("arrow_right"));
				start.addEventListener("click", () => this.launch(step));
				action.append(start);
				main.append(action);
			}
			return row;
		}

		toggle_collapsed() {
			this.collapsed = !this.collapsed;
			store_set(this.key("collapsed"), this.collapsed ? "1" : "0");
			this.render();
		}

		dismiss() {
			this.closed = true;
			this.remove();
			this.render_pill();
		}

		render_pill() {
			if (!this.is_workspace() || this.hidden_for_day()) return;
			if (this.pill) {
				this.pill.remove();
				this.pill = null;
			}
			const pill = node("button", "siraj-onboarding-pill");
			pill.type = "button";
			pill.append(icon("sparkle"), node("span", "", t(this.labels.eyebrow)));
			pill.addEventListener("click", () => {
				this.closed = false;
				this.load();
			});
			document.body.append(pill);
			this.pill = pill;
		}

		remove() {
			this.root?.remove();
			this.root = null;
			this.pill?.remove();
			this.pill = null;
		}

		hide_for_day() {
			store_set(this.key("hidden_until"), String(Date.now() + 24 * 60 * 60 * 1000));
			this.remove();
			notify(t(this.labels.hidden));
		}

		async skip_all() {
			const run = () => {
				window.frappe
					.xcall("siraj_research.api.onboarding.skip_all", { name: this.options.onboarding })
					.then((data) => {
						this.data = data;
						if (!data || data.is_complete) {
							this.remove();
							return;
						}
						this.render();
					})
					.catch(show_error);
			};
			if (window.frappe?.confirm) {
				window.frappe.confirm(t(this.labels.skip_confirm), run);
			} else if (window.confirm?.(t(this.labels.skip_confirm))) {
				run();
			}
		}

		async launch(step) {
			if (!step || step.can_action === 0) return;
			this.return_to = this.route();
			if (step.action === "Create Entry" || step.action === "Show Form Tour") {
				this.open_entry(step);
				return;
			}
			if (step.action === "Update Settings") {
				this.open_settings(step);
				return;
			}
			if (step.action === "View Report") {
				if (await this.mark(step)) this.open_report(step);
				return;
			}
			if (step.action === "Go to Page") {
				if (await this.mark(step)) this.open_page(step);
				return;
			}
			if (step.action === "View Docs") {
				if (step.path) window.open(step.path, "_blank", "noopener");
				await this.mark(step);
				return;
			}
			if (step.action === "Complete Onboarding") {
				window.frappe.set_route("workspace", slug(step.module || ""));
			}
		}

		open_entry(step) {
			const doctype = step.reference_document;
			if (!doctype) return;
			if (step.route_options) {
				try {
					const options = JSON.parse(step.route_options);
					if (options && typeof options === "object") window.frappe.route_options = options;
				} catch (error) {
					/* a malformed route_options must not stop the step */
				}
			}
			this.set_hooks(step, {
				after_load: (frm) => {
					if (step.form_tour) this.start_tour(frm, step.form_tour);
				},
				after_save: () => this.complete_and_return(step),
			});
			const route = step.is_single ? ["Form", doctype] : ["Form", doctype, "new"];
			window.frappe.set_route(...route);
		}

		open_settings(step) {
			const doctype = step.reference_document;
			if (!doctype) return;
			this.set_hooks(step, {
				after_load: (frm) => {
					try {
						frm.doc.__unsaved = true;
						frm.scroll_to_field?.(step.field);
					} catch (error) {
						/* the form still opens */
					}
				},
				after_save: () => this.complete_and_return(step),
			});
			window.frappe.set_route("Form", doctype);
		}

		set_hooks(step, hooks) {
			const doctype = step.reference_document;
			window.frappe.route_hooks = window.frappe.route_hooks || {};
			Object.entries(hooks).forEach(([event, callback]) => {
				const guarded = (frm) => {
					if (!frm || frm.doctype !== doctype) {
						window.frappe.route_hooks[event] = guarded;
						return;
					}
					callback(frm);
				};
				window.frappe.route_hooks[event] = guarded;
			});
		}

		start_tour(frm, tour_name) {
			const open = (tour) => {
				const instance = new SirajOnboardingTour(frm, tour, {
					onClose: (reason) => {
						if (reason === "dismiss" || reason === "done") this.return_to_workspace();
					},
				});
				instance.start();
			};
			const fallback = () => {
				if (frm?.tour?.init) {
					frm.tour.init({ tour_name }).then(() => frm.tour.start());
				}
			};
			if (window.frappe?.db?.get_doc) {
				window.frappe.db
					.get_doc("Form Tour", tour_name)
					.then(open)
					.catch(fallback);
			} else {
				fallback();
			}
		}

		return_to_workspace() {
			const route = this.return_to || ["workspace", this.options.workspace];
			try {
				window.frappe.set_route(...route);
			} catch (error) {
				window.frappe.set_route("workspace", this.options.workspace);
			}
		}

		async mark(step) {
			try {
				await window.frappe.xcall("frappe.desk.desktop.update_onboarding_step", {
					name: step.name,
					field: "is_complete",
					value: 1,
				});
				return true;
			} catch (error) {
				show_error(error);
				return false;
			}
		}

		async complete_and_return(step) {
			try {
				await window.frappe.xcall("frappe.desk.desktop.update_onboarding_step", {
					name: step.name,
					field: "is_complete",
					value: 1,
				});
				this.return_to_workspace();
			} catch (error) {
				show_error(error);
			}
		}

		open_report(step) {
			let route = ["query-report", step.reference_report];
			if (window.frappe.utils?.generate_route) {
				route = window.frappe.utils.generate_route({
					name: step.reference_report,
					type: "report",
					is_query_report: step.report_type !== "Report Builder",
					doctype: step.report_reference_doctype,
				});
			}
			window.frappe.set_route(route);
		}

		open_page(step) {
			const path = step.path || "";
			if (path.startsWith("/") && !path.startsWith("/desk")) {
				window.location.href = path;
				return;
			}
			window.frappe.set_route(path);
		}
	}

	window.SirajOnboardingTour = SirajOnboardingTour;
	window.SirajOnboarding = {
		Panel: SirajOnboardingPanel,
		Tour: SirajOnboardingTour,
		utils: { is_done, progress, next_step, slug, t },
		start(options) {
			const panel = new SirajOnboardingPanel(options);
			panel.watch_route();
			panel.sync();
			return panel;
		},
	};

	function boot() {
		if (!window.SIRAJ_ONBOARDING_CONFIG || window.SirajOnboarding.instance) return;
		if (!window.frappe?.xcall) return;
		window.SirajOnboarding.instance = window.SirajOnboarding.start(window.SIRAJ_ONBOARDING_CONFIG);
	}

	function boot_when_ready(attempt = 0) {
		if (window.frappe?.xcall) {
			boot();
			return;
		}
		if (attempt < 100) {
			window.setTimeout(() => boot_when_ready(attempt + 1), 100);
		}
	}

	if (typeof document !== "undefined") {
		if (document.readyState === "loading") {
			document.addEventListener("DOMContentLoaded", () => boot_when_ready(), { once: true });
		} else {
			boot_when_ready();
		}
	}
})();
