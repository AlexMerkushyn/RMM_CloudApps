/**
 * serviceSupport overrides for the self-hosted draw.io (copied over js/PostConfig.js by
 * scripts/install_drawio.sh). The editor runs embedded in a sandboxed iframe of the diagram module.
 */
// null'ing of global vars need to be after init.js (draw.io default)
window.ICONSEARCH_PATH = null;
window.ICON_SERVICE_PATH = null;

// draw.io hides the shape and format panels when screen.width <= 1024 (it checks the physical
// screen, not the iframe). Our editor is always shown in a large pane, so keep both panels.
if (window.EditorUi != null) {
	EditorUi.prototype.hsplitPosition = EditorUi.prototype.defaultSidebarWidth;
}
if (window.Editor != null) {
	Editor.smallScreenWidth = 600;
	// Store diagrams uncompressed: readable and searchable XML in the database
	Editor.compressXml = false;
	Editor.defaultCompressed = false;
}
