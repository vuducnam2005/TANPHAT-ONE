// Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
/**
 * Frontend release-status guard synced with backend `session.tp_release`.
 * Never grants access or bypasses backend enforcement; avoids triggering failing
 * RPCs and renders a friendly "Chức năng này chưa được phát hành." notice instead.
 */

import { session } from "@web/session";
import { findRouteByAction, getXmlIdByActionId } from "@tp_branding/brand_routes";

export const UNRELEASED_CLIENT_TAG = "tp_branding.feature_unreleased";
export const UNRELEASED_FALLBACK_URL = "/app/chuc-nang-chua-phat-hanh";
export const UNRELEASED_DEFAULT_MESSAGE = "Chức năng này chưa được phát hành.";

export function isFeatureReleased(featureKey, releaseOverride = undefined) {
    if (!featureKey) {
        return true;
    }
    const release = releaseOverride !== undefined ? releaseOverride : session?.tp_release;
    if (!release?.is_production) {
        return true;
    }
    if (release.features && featureKey in release.features) {
        return Boolean(release.features[featureKey]);
    }
    return false;
}

let lastBlockedPath = "";

export function getLastBlockedPath() {
    return lastBlockedPath;
}

export function setLastBlockedPath(path) {
    lastBlockedPath = String(path || "");
}

function cleanPath(path) {
    const raw = String(path || "").split(/[?#]/)[0].trim();
    if (!raw || raw === "/") {
        return "/";
    }
    return raw.replace(/\/+$/, "") || "/";
}

function normalizeAppPath(path) {
    const clean = cleanPath(path);
    if (clean === "/odoo") {
        return "/app";
    }
    if (clean.startsWith("/odoo/")) {
        return "/app/" + clean.slice("/odoo/".length);
    }
    if (clean.startsWith("/scoped_app/")) {
        return "/app/" + clean.slice("/scoped_app/".length);
    }
    return clean;
}

function pathMatchesPrefix(cleanAppPath, prefix) {
    const p = cleanPath(prefix);
    return cleanAppPath === p || cleanAppPath.startsWith(p + "/");
}

function isActionIdentifierUnreleased(identifier, release) {
    if (!identifier || !release?.is_production) {
        return false;
    }
    let target = identifier;
    if (typeof target === "string" && target.startsWith("action-")) {
        const raw = target.slice(7);
        target = /^\d+$/.test(raw) ? parseInt(raw, 10) : raw;
    }
    if (typeof target === "number") {
        if ((release.unreleased_action_ids || []).includes(target)) {
            return true;
        }
        const resolvedXmlid = getXmlIdByActionId(target);
        if (resolvedXmlid && isActionXmlidUnreleased(resolvedXmlid, release)) {
            return true;
        }
    }
    if (typeof target === "string") {
        if (target === UNRELEASED_CLIENT_TAG) {
            return false;
        }
        if (isActionXmlidUnreleased(target, release)) {
            return true;
        }
        if ((release.unreleased_action_tags || []).includes(target)) {
            return true;
        }
        if ((release.unreleased_action_tag_prefixes || []).some((pfx) => target.startsWith(pfx))) {
            return true;
        }
        const route = findRouteByAction(target);
        if (route && isUnreleasedPath(route.url, "", "", release)) {
            return true;
        }
    }
    return false;
}

function isActionXmlidUnreleased(xmlid, release) {
    if (!xmlid || !release?.is_production) {
        return false;
    }
    if ((release.unreleased_action_xmlids || []).includes(xmlid)) {
        return true;
    }
    return (release.unreleased_action_xmlid_prefixes || []).some((pfx) => xmlid.startsWith(pfx));
}

export function isUnreleasedPath(pathname, search = "", hash = "", releaseOverride = undefined) {
    const clean = normalizeAppPath(pathname);
    if (clean === UNRELEASED_FALLBACK_URL) {
        return { message: UNRELEASED_DEFAULT_MESSAGE, requested: clean };
    }

    const release = releaseOverride !== undefined ? releaseOverride : session.tp_release;
    if (!release?.is_production) {
        return null;
    }

    if (clean === "/app" || clean === "/app/trang-chu" || clean === "/app/tp-home") {
        const hashMatch = String(hash || "").match(/(?:unit|detail)=([a-z0-9_-]+)/);
        const unitKey = hashMatch ? hashMatch[1] : "";
        if (unitKey && (release.unreleased_hash_unit_keys || []).includes(unitKey)) {
            return {
                message: release.unreleased_message || UNRELEASED_DEFAULT_MESSAGE,
                requested: `${clean}#unit=${unitKey}`,
            };
        }
        return null;
    }

    if ((release.unreleased_url_exact || []).includes(clean)) {
        return { message: release.unreleased_message || UNRELEASED_DEFAULT_MESSAGE, requested: clean };
    }
    if ((release.unreleased_url_prefixes || []).some((p) => pathMatchesPrefix(clean, p))) {
        return { message: release.unreleased_message || UNRELEASED_DEFAULT_MESSAGE, requested: clean };
    }
    if ((release.unreleased_url_slug_prefixes || []).some((sp) => clean.startsWith(sp))) {
        return { message: release.unreleased_message || UNRELEASED_DEFAULT_MESSAGE, requested: clean };
    }

    const actionMatch = clean.match(/^\/app\/action-([^/]+)/);
    if (actionMatch && isActionIdentifierUnreleased(actionMatch[1], release)) {
        return { message: release.unreleased_message || UNRELEASED_DEFAULT_MESSAGE, requested: clean };
    }

    const modelMatch = clean.match(/^\/app\/m-([a-z0-9_.]+)/);
    if (modelMatch && (release.unreleased_models || []).includes(modelMatch[1])) {
        return { message: release.unreleased_message || UNRELEASED_DEFAULT_MESSAGE, requested: clean };
    }

    return null;
}

export function isUnreleasedState(state, releaseOverride = undefined) {
    const release = releaseOverride !== undefined ? releaseOverride : session.tp_release;
    if (!release?.is_production || !state) {
        return false;
    }
    const active = state.actionStack?.at(-1) || state;
    if (active?.action && isActionIdentifierUnreleased(active.action, release)) {
        return true;
    }
    if (active?.model && (release.unreleased_models || []).includes(active.model)) {
        return true;
    }
    return false;
}
