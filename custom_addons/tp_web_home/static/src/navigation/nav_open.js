/**
 * NAV-GROUPS-001 — open a resolved navigation leaf through the native services only.
 *
 * Menus go through `menu.selectMenu` and every other entry through `action.doAction` with
 * `clearBreadcrumbs`, exactly like a native menu click: the action service runs the current
 * view's leave hooks, so unsaved-form handling stays the platform's (no silent save, no
 * discarded input, no custom bypass).
 */
export async function openNavLeaf({ menu, action }, leaf, options = {}) {
    if (!leaf) {
        return;
    }
    if (leaf.navKind === "menu" || (!leaf.navKind && leaf.actionID && leaf.id)) {
        await menu.selectMenu(leaf);
        return;
    }
    if (leaf.navKind === "action") {
        const app = leaf.appID ? menu.getMenu?.(leaf.appID) : null;
        // `stackPosition: "replaceCurrentAction"` reopens a leaf in place (F5 filter restore).
        const position = options.stackPosition
            ? { stackPosition: options.stackPosition }
            : { clearBreadcrumbs: true };
        await action.doAction(leaf.actionXmlid, {
            ...position,
            additionalContext: { ...(leaf.context || {}) },
            onActionReady: () => {
                if (app) {
                    menu.setCurrentMenu(app);
                }
            },
        });
        return;
    }
    if (leaf.actionXmlid) {
        await action.doAction(leaf.actionXmlid, { clearBreadcrumbs: true });
    }
}

export function isModifiedNavClick(ev) {
    return Boolean(ev && (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.button > 0));
}
