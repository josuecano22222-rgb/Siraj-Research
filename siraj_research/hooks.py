app_name = "siraj_research"
app_title = "Siraj Research"
app_publisher = "siraj_research"
app_description = "siraj_research"
app_email = "josuecano22222@gmail.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

after_install = "siraj_research.setup.install.after_install"

# Frappe leaves the scheduled jobs of a removed app behind until the next migrate.
# They would run every night against tables that no longer exist.
after_uninstall = "frappe.core.doctype.scheduled_job_type.scheduled_job_type.sync_jobs"

# Runs in Frappe's pre_schema_updates, before any DocType is synced: a checkout
# older than the database must not drop the columns the database is built on.
# See siraj_research/guards.py and docs/deploy-runbook-v2.4.md.
before_migrate = "siraj_research.guards.before_migrate"
after_migrate = [
	# Nothing can be saved on a site without a Data Group. Versions before 2.13 did
	# not create one, and install-app marks the patch that does as already done.
	"siraj_research.setup.install.ensure_default_data_group",
	"siraj_research.setup.install.ensure_default_workflow_state",
	"siraj_research.setup.install.ensure_indexes",
	"siraj_research.setup.install.sync_insight_widgets",
	"siraj_research.setup.install.sync_app_navigation",
	"siraj_research.setup.install.ensure_hierarchy_autoname",
	# Country rows are layer 3 of the country identity index (see
	# docs/country-field-visibility.md · the index is memoised per process).
	"siraj_research.country_admin_config.clear_country_index_cache",
]

fixtures = [
	# the four SIRAJ roles; the DocPerm rows on the DocTypes name them
	{
		"dt": "Role",
		"filters": [
			[
				"name",
				"in",
				[
					"SIRAJ Viewer",
					"SIRAJ Researcher",
					"SIRAJ Reviewer",
					"SIRAJ Administrator",
				],
			]
		],
	},
	{"dt": "Workflow", "filters": [["name", "=", "SIRAJ Review"]]},
	{"dt": "Workflow State"},
	{"dt": "Workflow Action Master"},
]

# App-shipped desk content, imported by `frappe.model.sync` during install and
# migrate. Number Cards / Dashboard Charts are the workspace's live insights;
# Custom HTML Block carries the bilingual field guide the workspace renders.
# The after_migrate force-import remains a separate compatibility path and must
# be reviewed against site customizations before it is changed or removed.
importable_doctypes = [
	"Number Card",
	"Dashboard Chart",
	"Custom HTML Block",
]

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": "siraj_research",
		"logo": "/assets/siraj_research/images/siraj-app-mark.png",
		"title": "Siraj Research",
		# v16 serves the desk at /desk; /app/* is a compatibility redirect. The
		# dock (dock/siraj_research/siraj_research.json) is the app's rail.
		"route": "/desk/siraj-research",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/siraj_research/css/siraj_research.css"
#
# JS is shipped as a Frappe esbuild bundle so `bench build` rewrites it to
# a content-hashed filename under public/dist/ (any source change → new
# URL → guaranteed cache bust).
#
# CSS is served as fixed /assets paths with an explicit build-stamp query
# string (?v=…). We can't use a CSS bundle because Frappe's postcss2
# esbuild plugin copies only the bundle entry file to a temp directory
# before resolving @import; sibling @import './foo.css' then fails with
# ENOENT (observed 2026-11-17, bench 01471c4→3974662). The ?v= query
# string forces the browser to re-request on every build, which is
# sufficient for CSS (small files, no code split concerns).
from siraj_research.record_icons import SIRAJ_BUILD as _SIRAJ_BUILD

_CSS_VER = "?v=" + _SIRAJ_BUILD
app_include_js = [
	"siraj.bundle.js",
	"/assets/siraj_research/js/siraj-audit.js",
]
app_include_css = [
	"/assets/siraj_research/css/siraj-hierarchy.css" + _CSS_VER,
	"/assets/siraj_research/css/siraj-map-toolbar.css" + _CSS_VER,
	"/assets/siraj_research/css/siraj-icons.css" + _CSS_VER,
	"/assets/siraj_research/css/siraj-map-advanced.css" + _CSS_VER,
	"/assets/siraj_research/css/siraj-profile-fields.css" + _CSS_VER,
	"/assets/siraj_research/css/siraj-catalogue.css" + _CSS_VER,
	"/assets/siraj_research/css/siraj-onboarding.css" + _CSS_VER,
]

# Inject per-doctype metadata on every page load so the client has the same
# colour/glyph catalogue the server uses.
boot_session = "siraj_research.record_icons.boot_session"

# include js, css files in header of web template
# web_include_css = "/assets/siraj_research/css/siraj_research.css"
# web_include_js = "/assets/siraj_research/js/siraj_research.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "siraj_research/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Boundary Dataset": "public/js/boundary_dataset.js",
	"Country": "public/js/country_catalogue.js",
	"Geo Settings": "public/js/geo_settings.js",
	"Natural Earth Vector Pack": "public/js/natural_earth_vector_pack.js",
}
# Standard per-DocType tree scripts live beside their DocType JSON files.
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "siraj_research/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": "siraj_research.jinja_utils",
}

# Installation
# ------------

# before_install = "siraj_research.install.before_install"
# after_install = "siraj_research.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "siraj_research.uninstall.before_uninstall"
# after_uninstall = "siraj_research.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "siraj_research.utils.before_app_install"
# after_app_install = "siraj_research.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "siraj_research.utils.before_app_uninstall"
# after_app_uninstall = "siraj_research.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "siraj_research.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "siraj_research.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "siraj_research.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["siraj_research.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# One registry drives all three isolation layers. Add protected DocTypes here only.
SCOPED_DOCTYPES = [
	"Command Appointment",
	"Institution",
	"Military Unit",
	"Mission",
	"Operational Deployment",
	"Person",
	"Person Position",
	"Place",
	"Relationship",
	"Shared Record",
	"Siraj Event",
	"Source",
	"Training Exercise",
]

# Lists show the review state as a coloured indicator. A Shared Record has none.
doctype_list_js = {
	dt: "public/js/siraj-review-list.js"
	for dt in (*SCOPED_DOCTYPES, "Armament", "Unit Classification")
	if dt != "Shared Record"
}

permission_query_conditions = {
	dt: "siraj_research.permissions.get_permission_query_conditions" for dt in SCOPED_DOCTYPES
}
has_permission = {dt: "siraj_research.permissions.has_permission" for dt in SCOPED_DOCTYPES}
# Tag Links copy the title of the record they tag.
permission_query_conditions["Tag Link"] = "siraj_research.permissions.tag_link_conditions"
has_permission["Tag Link"] = "siraj_research.permissions.has_tag_link_permission"
doctype_js.update({dt: "public/js/data_group_scope.js" for dt in SCOPED_DOCTYPES})
# Entity forms also show the Relationships panel (api/entity_relationships.py).
# Connections cannot list Relationship rows: their endpoints are Dynamic Links.
for _entity in ("Person", "Institution", "Place", "Military Unit", "Siraj Event"):
	doctype_js[_entity] = ["public/js/data_group_scope.js", "public/js/entity_relationships.js"]

# The five forms that ship a guided Form Tour get a "Take a guided tour" menu
# item. The tour records are per-user (User.onboarding_status), so the menu is
# the way back after the site-wide Module Onboarding checklist retires. It is
# registered here, on the form, and never started on load.
for _tour_doctype in ("Source", "Person", "Place", "Institution", "Siraj Event"):
	_tour_js = doctype_js.get(_tour_doctype) or []
	if isinstance(_tour_js, str):
		_tour_js = [_tour_js]
	doctype_js[_tour_doctype] = [*_tour_js, "public/js/form_tours.js"]

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	dt: {"validate": ["siraj_research.geo_doc_events.auto_fill_hierarchy"]}
	for dt in (
		"Person", "Institution", "Place", "Siraj Event",
		"Military Unit", "Operational Deployment",
		"Governorate", "District", "Municipality", "Village",
		"Community", "Gazetteer Place",
	)
}
for _unit in ("Municipality", "Village", "Community"):
	doc_events[_unit]["validate"].append("siraj_research.geo_hierarchy.set_ancestors")
for _scoped_doctype in SCOPED_DOCTYPES:
	_events = doc_events.setdefault(_scoped_doctype, {})
	_events["before_validate"] = "siraj_research.permissions.stamp_and_lock_data_group"
	_events.setdefault("validate", []).extend(
		[
			"siraj_research.permissions.validate_same_data_group_links",
			"siraj_research.doc_validation.validate_period_order",
		]
	)

doc_events["DocShare"] = {"validate": "siraj_research.permissions.refuse_share"}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily_long": [
		"siraj_research.tile_cache.prune_cache",
		"siraj_research.geo_online.prune_answers",
	],
}

# Testing
# -------

# before_tests = "siraj_research.install.before_tests"

# Overriding Methods
# ------------------------------
#
override_whitelisted_methods = {
	"frappe.desk.doctype.dashboard_chart.dashboard_chart.get": "siraj_research.api.charts.get_chart",
	"frappe.desk.listview.get_group_by_count": "siraj_research.api.listview.get_group_by_count",
	"frappe.desk.doctype.tag.tag.get_tagged_docs": "siraj_research.api.tags.get_tagged_docs",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "siraj_research.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
before_request = ["siraj_research.database.read_latest_in_request"]
# after_request = ["siraj_research.utils.after_request"]

# Job Events
# ----------
before_job = ["siraj_research.database.read_latest_in_job"]
# after_job = ["siraj_research.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"siraj_research.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
