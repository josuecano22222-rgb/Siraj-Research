/* SIRAJ's onboarding panel configuration.
 *
 * The panel itself is reusable: `SirajOnboarding.start(options)` accepts another
 * onboarding/workspace pair. Only this file is SIRAJ-specific. Task names,
 * descriptions, optional flags, completion rules and tour steps come from the
 * Module Onboarding / Onboarding Step / Form Tour records, not from this file.
 */
window.SIRAJ_ONBOARDING_CONFIG = {
	onboarding: "SIRAJ Research Setup",
	workspace: "siraj-research",
	heading: "Let's set up SIRAJ Research",
	intro: "A short checklist. Each step opens the form and a guided, field-by-field tour.",
	// Prefix for the per-user "collapsed" and "hide for a day" state.
	storage_key: "siraj-onboarding",
};
