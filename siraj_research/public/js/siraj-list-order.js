// Give the records of a SIRAJ list one fixed order.
//
// Records with an equal value in the chosen column (sort order, state, country) have no
// order of their own: the database then repeats some of them on the next page and never
// shows others. Frappe's link search and report export add the name for the same reason.
(() => {
	const base = frappe.views?.BaseList?.prototype;
	if (!base) return;
	const get_args = base.get_args;
	base.get_args = function () {
		const args = get_args.call(this);
		const name = `\`tab${this.doctype}\`.\`name\``;
		if (args.order_by && this.meta?.module === 'Siraj Research' && !args.order_by.includes(name)) {
			args.order_by += `, ${name} asc`;
		}
		return args;
	};
})();
