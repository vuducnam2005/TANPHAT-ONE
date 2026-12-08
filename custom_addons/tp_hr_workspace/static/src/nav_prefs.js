import { proxy } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { user } from "@web/core/user";
import { session } from "@web/session";

/**
 * NAV-GROUPS-001 — display preferences of the grouped sidebar (density, motion, wide-screen
 * rail). Stored per browser/user/company like the HR preferences; the accordion open state is
 * deliberately NOT stored: it is reset on every group entry so a tile always opens collapsed.
 */
function identity() {
    return `${session.db || ""}:${user.userId || 0}:${user.activeCompanies?.map((c) => c.id).join(",") || ""}`;
}
function storageKey() {
    return `tp_nav_ui:v1:${identity()}`;
}
export function navDefaults() {
    return { collapsed: false, density: "comfortable", motion: "auto", groups: null };
}
function sanitize(raw) {
    const value = navDefaults();
    if (!raw || typeof raw !== "object") {
        return value;
    }
    if (typeof raw.collapsed === "boolean") {
        value.collapsed = raw.collapsed;
    }
    if (["comfortable", "compact"].includes(raw.density)) {
        value.density = raw.density;
    }
    if (["auto", "reduced"].includes(raw.motion)) {
        value.motion = raw.motion;
    }
    return value;
}
function load() {
    try {
        return sanitize(JSON.parse(browser.localStorage.getItem(storageKey()) || "null"));
    } catch {
        return navDefaults();
    }
}
export const navPrefs = proxy(load());
export function saveNavPrefs(changes = {}) {
    Object.assign(navPrefs, sanitize({ ...navPrefs, ...changes }));
    try {
        browser.localStorage.setItem(storageKey(), JSON.stringify(navPrefs));
    } catch {
        // unavailable storage keeps this tab usable
    }
}
export function resetNavPrefs() {
    try {
        browser.localStorage.removeItem(storageKey());
    } catch {
        // unavailable
    }
    Object.assign(navPrefs, navDefaults());
}

/** Last leaf used in a group, per tab (reload/deep-link tie breaker only). */
export function readNavLastLeaf(groupKey) {
    try {
        return browser.sessionStorage.getItem(`tp_nav_ui:last_leaf:${groupKey}`) || "";
    } catch {
        return "";
    }
}
export function writeNavLastLeaf(groupKey, navKey) {
    try {
        const key = `tp_nav_ui:last_leaf:${groupKey}`;
        if (navKey) {
            browser.sessionStorage.setItem(key, navKey);
        } else {
            browser.sessionStorage.removeItem(key);
        }
    } catch {
        // sessionStorage unavailable
    }
}
