import { normalizeSearch } from "./home_catalog";
import { buildNavHomeTiles, indexMenus, NAV_GROUP_BY_KEY } from "../navigation/nav_catalog";

export const HOME_LAYOUT_SCHEMA_VERSION = 1;
export const MAX_SECTIONS = 6;
export const MAX_SHORTCUTS = 60;
export const MAX_FOLDERS = 20;
export const MAX_FOLDER_CHILDREN = 24;
export const MAX_LABEL_LEN = 60;

const UNSAFE_TEXT_RE = /(<|>|javascript\s*:|vbscript\s*:|data\s*:|[\x00-\x1f\x7f])/i;

export function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
}

export function validateClientText(value, { label = "Tên hiển thị", required = false, maxLen = MAX_LABEL_LEN } = {}) {
    const trimmed = String(value ?? "").replace(/\s+/g, " ").trim();
    if (required && !trimmed) {
        return { ok: false, value: trimmed, message: `Vui lòng nhập ${label.toLowerCase()}.` };
    }
    if (trimmed.length > maxLen) {
        return { ok: false, value: trimmed, message: `${label} không được vượt quá ${maxLen} ký tự.` };
    }
    if (trimmed && UNSAFE_TEXT_RE.test(trimmed)) {
        return { ok: false, value: trimmed, message: `${label} chỉ nhận văn bản thuần, không chứa thẻ HTML hoặc mã lệnh.` };
    }
    return { ok: true, value: trimmed, message: "" };
}

export function collectAllIds(config) {
    const ids = new Set();
    for (const sec of config?.sections || []) {
        if (sec.id) {
            ids.add(sec.id);
        }
        for (const item of sec.items || []) {
            if (item.id) {
                ids.add(item.id);
            }
            for (const child of item.children || []) {
                if (child.id) {
                    ids.add(child.id);
                }
            }
        }
    }
    return ids;
}

export function collectPinnedTargets(config) {
    const set = new Set();
    for (const sec of config?.sections || []) {
        for (const item of sec.items || []) {
            if (item.kind === "shortcut" && item.target_key) {
                set.add(item.target_key);
            } else if (item.kind === "folder") {
                for (const child of item.children || []) {
                    if (child.target_key) {
                        set.add(child.target_key);
                    }
                }
            }
        }
    }
    return set;
}

export function generateStableId(prefix, config) {
    const existing = collectAllIds(config);
    let counter = 1;
    const base = String(prefix || "item").replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 32) || "item";
    while (existing.has(`${base}_${counter}`)) {
        counter += 1;
    }
    return `${base}_${counter}`;
}

export function findItemLocation(config, itemId) {
    for (let sIdx = 0; sIdx < (config?.sections || []).length; sIdx++) {
        const sec = config.sections[sIdx];
        const items = sec.items || [];
        for (let iIdx = 0; iIdx < items.length; iIdx++) {
            const item = items[iIdx];
            if (item.id === itemId) {
                return { type: "section_item", sectionIndex: sIdx, sectionId: sec.id, itemIndex: iIdx, item };
            }
            if (item.kind === "folder") {
                const kids = item.children || [];
                for (let cIdx = 0; cIdx < kids.length; cIdx++) {
                    if (kids[cIdx].id === itemId) {
                        return {
                            type: "folder_child",
                            sectionIndex: sIdx,
                            sectionId: sec.id,
                            folderIndex: iIdx,
                            folderId: item.id,
                            folder: item,
                            childIndex: cIdx,
                            item: kids[cIdx],
                        };
                    }
                }
            }
        }
    }
    return null;
}

export function cleanupEmptyExtraSections(config) {
    const next = deepClone(config);
    if (!Array.isArray(next.sections) || !next.sections.length) {
        next.sections = [{ id: "sec_main", title: "", items: [] }];
        return next;
    }
    next.sections = next.sections.filter((sec, idx) => idx === 0 || (sec.items && sec.items.length > 0));
    if (!next.sections.length) {
        next.sections = [{ id: "sec_main", title: "", items: [] }];
    }
    return next;
}

export function moveItemToSection(config, sourceId, targetSectionId, targetIndex) {
    const next = deepClone(config);
    const loc = findItemLocation(next, sourceId);
    if (!loc) {
        return next;
    }
    let extracted;
    if (loc.type === "section_item") {
        extracted = next.sections[loc.sectionIndex].items.splice(loc.itemIndex, 1)[0];
    } else {
        extracted = next.sections[loc.sectionIndex].items[loc.folderIndex].children.splice(loc.childIndex, 1)[0];
        extracted.size = extracted.size || next.grid?.default_tile_size || "md";
    }
    let destSec = next.sections.find((s) => s.id === targetSectionId);
    if (!destSec) {
        destSec = next.sections[0];
    }
    let insertAt = typeof targetIndex === "number" ? targetIndex : destSec.items.length;
    if (loc.type === "section_item" && loc.sectionId === destSec.id && loc.itemIndex < insertAt) {
        insertAt = Math.max(0, insertAt - 1);
    }
    insertAt = Math.max(0, Math.min(insertAt, destSec.items.length));
    destSec.items.splice(insertAt, 0, extracted);
    return cleanupEmptyExtraSections(next);
}

export function mergeItemIntoTarget(config, sourceId, targetId, { folderLabel = "Nhóm mới" } = {}) {
    if (!sourceId || !targetId || sourceId === targetId) {
        return config;
    }
    const next = deepClone(config);
    const srcLoc = findItemLocation(next, sourceId);
    const dstLoc = findItemLocation(next, targetId);
    if (!srcLoc || !dstLoc) {
        return next;
    }
    // Single-level folder constraint: never nest a folder inside another folder or merge two folders.
    if (srcLoc.item.kind !== "shortcut") {
        return next;
    }
    if (dstLoc.type === "folder_child") {
        return next;
    }
    // Remove source shortcut
    let srcItem;
    if (srcLoc.type === "section_item") {
        srcItem = next.sections[srcLoc.sectionIndex].items.splice(srcLoc.itemIndex, 1)[0];
    } else {
        srcItem = next.sections[srcLoc.sectionIndex].items[srcLoc.folderIndex].children.splice(srcLoc.childIndex, 1)[0];
    }
    const cleanChild = {
        id: srcItem.id,
        kind: "shortcut",
        target_key: srcItem.target_key,
        label: srcItem.label || "",
        icon: srcItem.icon || "",
        palette: srcItem.palette || "",
    };

    // Re-locate target after removal
    const dstNow = findItemLocation(next, targetId);
    if (!dstNow || dstNow.type !== "section_item") {
        return config;
    }
    const dstItem = next.sections[dstNow.sectionIndex].items[dstNow.itemIndex];
    if (dstItem.kind === "folder") {
        if ((dstItem.children || []).length >= MAX_FOLDER_CHILDREN) {
            return config;
        }
        dstItem.children = [...(dstItem.children || []), cleanChild];
    } else if (dstItem.kind === "shortcut") {
        const folderId = generateStableId("fld", next);
        const targetAsChild = {
            id: dstItem.id,
            kind: "shortcut",
            target_key: dstItem.target_key,
            label: dstItem.label || "",
            icon: dstItem.icon || "",
            palette: dstItem.palette || "",
        };
        next.sections[dstNow.sectionIndex].items[dstNow.itemIndex] = {
            id: folderId,
            kind: "folder",
            label: folderLabel || "Nhóm mới",
            icon: "",
            palette: dstItem.palette || "",
            size: dstItem.size || "md",
            children: [targetAsChild, cleanChild],
        };
    }
    return cleanupEmptyExtraSections(next);
}

export function reorderFolderChild(config, folderId, childId, targetIndex) {
    const next = deepClone(config);
    const loc = findItemLocation(next, folderId);
    if (!loc || loc.type !== "section_item" || loc.item.kind !== "folder") {
        return next;
    }
    const kids = loc.item.children || [];
    const fromIdx = kids.findIndex((c) => c.id === childId);
    if (fromIdx < 0) {
        return next;
    }
    const [moved] = kids.splice(fromIdx, 1);
    let toIdx = typeof targetIndex === "number" ? targetIndex : kids.length;
    if (fromIdx < toIdx) {
        toIdx = Math.max(0, toIdx - 1);
    }
    toIdx = Math.max(0, Math.min(toIdx, kids.length));
    kids.splice(toIdx, 0, moved);
    return next;
}

export function dissolveFolder(config, folderId) {
    const next = deepClone(config);
    const loc = findItemLocation(next, folderId);
    if (!loc || loc.type !== "section_item" || loc.item.kind !== "folder") {
        return next;
    }
    const defaultSize = next.grid?.default_tile_size || "md";
    const unpacked = (loc.item.children || []).map((child) => ({
        ...child,
        kind: "shortcut",
        size: child.size || defaultSize,
    }));
    next.sections[loc.sectionIndex].items.splice(loc.itemIndex, 1, ...unpacked);
    return cleanupEmptyExtraSections(next);
}

export function addCatalogShortcut(config, catalogItem, { sectionId = "", index = null, folderId = "" } = {}) {
    if (!catalogItem?.target_key) {
        return config;
    }
    const pinned = collectPinnedTargets(config);
    if (pinned.has(catalogItem.target_key)) {
        return config;
    }
    const next = deepClone(config);
    const slug = catalogItem.target_key.split(":").slice(-1)[0].replace(/[^a-zA-Z0-9_-]/g, "_");
    const newId = generateStableId(`item_${slug}`, next);
    const shortcut = {
        id: newId,
        kind: "shortcut",
        target_key: catalogItem.target_key,
        label: "",
        icon: "",
        palette: "",
        size: next.grid?.default_tile_size || "md",
    };

    if (folderId) {
        const fLoc = findItemLocation(next, folderId);
        if (fLoc && fLoc.type === "section_item" && fLoc.item.kind === "folder") {
            if ((fLoc.item.children || []).length < MAX_FOLDER_CHILDREN) {
                const { size: _s, ...childShortcut } = shortcut;
                fLoc.item.children.push(childShortcut);
            }
            return next;
        }
    }

    let sec = next.sections.find((s) => s.id === sectionId) || next.sections[0];
    if (!sec) {
        sec = { id: "sec_main", title: "", items: [] };
        next.sections.push(sec);
    }
    const insertAt =
        typeof index === "number" ? Math.max(0, Math.min(index, sec.items.length)) : sec.items.length;
    sec.items.splice(insertAt, 0, shortcut);
    return next;
}

export function createFolderWithTargets(config, { label, icon = "", palette = "", targetKeys = [], existingItemIds = [] }) {
    const next = deepClone(config);
    const folderId = generateStableId("fld", next);
    const children = [];

    // Move any selected existing top-level items into the new folder
    for (const id of existingItemIds) {
        const loc = findItemLocation(next, id);
        if (loc && loc.item.kind === "shortcut") {
            let extracted;
            if (loc.type === "section_item") {
                extracted = next.sections[loc.sectionIndex].items.splice(loc.itemIndex, 1)[0];
            } else {
                extracted = next.sections[loc.sectionIndex].items[loc.folderIndex].children.splice(loc.childIndex, 1)[0];
            }
            children.push({
                id: extracted.id,
                kind: "shortcut",
                target_key: extracted.target_key,
                label: extracted.label || "",
                icon: extracted.icon || "",
                palette: extracted.palette || "",
            });
        }
    }

    const pinned = collectPinnedTargets(next);
    for (const tk of targetKeys) {
        if (pinned.has(tk) || children.some((c) => c.target_key === tk)) {
            continue;
        }
        const slug = tk.split(":").slice(-1)[0].replace(/[^a-zA-Z0-9_-]/g, "_");
        children.push({
            id: generateStableId(`item_${slug}`, next),
            kind: "shortcut",
            target_key: tk,
            label: "",
            icon: "",
            palette: "",
        });
        pinned.add(tk);
    }

    if (!next.sections.length) {
        next.sections.push({ id: "sec_main", title: "", items: [] });
    }
    next.sections[0].items.push({
        id: folderId,
        kind: "folder",
        label: label || "Nhóm ứng dụng",
        icon: icon || "",
        palette: palette || "",
        size: next.grid?.default_tile_size || "md",
        children: children.slice(0, MAX_FOLDER_CHILDREN),
    });
    return { config: cleanupEmptyExtraSections(next), folderId };
}

export function removeItem(config, itemId) {
    const next = deepClone(config);
    const loc = findItemLocation(next, itemId);
    if (!loc) {
        return next;
    }
    if (loc.type === "section_item") {
        next.sections[loc.sectionIndex].items.splice(loc.itemIndex, 1);
    } else {
        next.sections[loc.sectionIndex].items[loc.folderIndex].children.splice(loc.childIndex, 1);
    }
    return cleanupEmptyExtraSections(next);
}

export function updateItemMeta(config, itemId, patch) {
    const next = deepClone(config);
    const loc = findItemLocation(next, itemId);
    if (!loc) {
        return next;
    }
    const target = loc.item;
    if ("label" in patch) {
        target.label = patch.label;
    }
    if ("icon" in patch) {
        target.icon = patch.icon;
    }
    if ("palette" in patch) {
        target.palette = patch.palette;
    }
    if ("size" in patch && loc.type === "section_item") {
        target.size = patch.size;
    }
    return next;
}

export function createNewSectionWithItem(config, sourceId, title = "Nhóm ứng dụng mới") {
    const next = deepClone(config);
    if ((next.sections || []).length >= MAX_SECTIONS) {
        return next;
    }
    const loc = findItemLocation(next, sourceId);
    if (!loc) {
        return next;
    }
    let extracted;
    if (loc.type === "section_item") {
        extracted = next.sections[loc.sectionIndex].items.splice(loc.itemIndex, 1)[0];
    } else {
        extracted = next.sections[loc.sectionIndex].items[loc.folderIndex].children.splice(loc.childIndex, 1)[0];
        extracted.size = extracted.size || next.grid?.default_tile_size || "md";
    }
    const secId = generateStableId("sec", next);
    next.sections.push({
        id: secId,
        title: title || `Khu vực ${next.sections.length + 1}`,
        items: [extracted],
    });
    return cleanupEmptyExtraSections(next);
}

export function addCatalogItemToNewSection(config, catalogItem, title = "Khu vực mới") {
    if (!catalogItem?.target_key || (config?.sections || []).length >= MAX_SECTIONS) {
        return config;
    }
    if (collectPinnedTargets(config).has(catalogItem.target_key)) {
        return config;
    }
    const next = deepClone(config);
    const secId = generateStableId("sec", next);
    const slug = catalogItem.target_key.split(":").slice(-1)[0].replace(/[^a-zA-Z0-9_-]/g, "_");
    next.sections.push({
        id: secId,
        title: title || `Khu vực ${next.sections.length + 1}`,
        items: [
            {
                id: generateStableId(`item_${slug}`, next),
                kind: "shortcut",
                target_key: catalogItem.target_key,
                label: "",
                icon: "",
                palette: "",
                size: next.grid?.default_tile_size || "md",
            },
        ],
    });
    return next;
}

export function renameSection(config, sectionId, title) {
    const next = deepClone(config);
    const sec = (next.sections || []).find((s) => s.id === sectionId);
    if (sec) {
        sec.title = title;
    }
    return next;
}

export function updateGridSettings(config, patch) {
    const next = deepClone(config);
    next.grid = { ...(next.grid || {}), ...patch };
    return next;
}

/**
 * Resolve a server-projected or draft layout config against the user's live `catalog` &
 * `menuService` tree so every visible tile binds directly to the real Odoo menu/action!
 */
export function resolveLayoutSectionsForRender(layoutConfig, catalog, rootMenuTree, { editMode = false, catalogMetaByKey = null } = {}) {
    if (!layoutConfig || !Array.isArray(layoutConfig.sections)) {
        return null;
    }
    const navGroups = catalog?.navGroups || [];
    const navGroupByKey = Object.fromEntries(navGroups.map((g) => [g.key, g]));
    const navTilesByGroupKey = Object.fromEntries(
        buildNavHomeTiles(navGroups).map((t) => [t.navGroupKey, t])
    );
    const menusByXmlid = indexMenus(rootMenuTree);

    const resolveShortcut = (item) => {
        const tkey = item.target_key || "";
        const meta = catalogMetaByKey?.[tkey] || null;
        let navLeaf = null;
        let menuNode = null;
        let href = "";
        let xmlid = item.menu_xmlid || meta?.menu_xmlid || "";
        let origLabel = item.original_label || meta?.label || "";
        let defaultIcon = item.effective_icon || meta?.icon || "grid-four";
        let defaultPalette = item.effective_palette || meta?.palette || "all-apps";
        let tooltip = item.description || meta?.description || "";
        let aliases = item.aliases || meta?.aliases || "";
        let resolved = false;

        if (tkey.startsWith("nav_group:")) {
            const gKey = tkey.slice("nav_group:".length);
            const tile = navTilesByGroupKey[gKey];
            const spec = NAV_GROUP_BY_KEY[gKey];
            if (tile) {
                resolved = true;
                navLeaf = tile.navLeaf;
                href = tile.href || "";
                xmlid = tile.xmlid || xmlid;
                origLabel = origLabel || tile.gridLabel || tile.label;
                defaultIcon = tile.gridIcon || defaultIcon;
                defaultPalette = tile.palette || defaultPalette;
                tooltip = tile.tooltip || tooltip;
                aliases = `${aliases} ${spec?.aliases || ""}`;
            } else if (editMode && spec) {
                origLabel = origLabel || spec.label;
                defaultIcon = spec.homeIcon || defaultIcon;
                defaultPalette = spec.palette || defaultPalette;
            }
        } else if (tkey.startsWith("nav_section:")) {
            const parts = tkey.split(":");
            const gKey = parts[1];
            const sKey = parts[2];
            const grp = navGroupByKey[gKey];
            const sec = grp?.sections?.find((s) => s.key === sKey);
            if (sec && sec.status === "active" && sec.target) {
                resolved = true;
                navLeaf = sec.target;
                href = sec.target.href || sec.pageUrl || "";
                xmlid = sec.target.xmlid || sec.pageXmlid || xmlid;
                origLabel = origLabel || sec.label;
                tooltip = sec.description || tooltip;
                aliases = `${aliases} ${sec.aliases || ""}`;
            } else if (editMode && meta) {
                origLabel = origLabel || meta.label;
            }
        } else if (tkey.startsWith("menu:")) {
            const mXmlid = tkey.slice("menu:".length);
            const node = menusByXmlid.get(mXmlid);
            if (node && node.actionID) {
                resolved = true;
                menuNode = node;
                xmlid = node.xmlid || mXmlid;
                origLabel = origLabel || meta?.label || node.name;
                if (node.actionPath || node.actionID) {
                    const matchedUserApp = (catalog?.userApps || []).find((a) => a.xmlid === mXmlid);
                    href = matchedUserApp?.href || "";
                }
            }
        }

        if (!resolved && !editMode) {
            return null;
        }

        const customLabel = item.label || "";
        const displayLabel = customLabel || origLabel || tkey;
        const icon = item.icon || defaultIcon || "grid-four";
        const palette = item.palette || defaultPalette || "all-apps";

        return {
            id: item.id,
            key: item.id,
            kind: "shortcut",
            target_key: tkey,
            label: customLabel,
            displayLabel,
            gridLabel: displayLabel,
            originalLabel: origLabel || displayLabel,
            icon: item.icon || "",
            gridIcon: icon,
            svgIcon: icon,
            palette,
            customPalette: item.palette || "",
            size: item.size || "md",
            navLeaf,
            menu: menuNode,
            href,
            xmlid,
            tooltip: tooltip || displayLabel,
            unavailable: !resolved,
            search: normalizeSearch(`${displayLabel} ${origLabel} ${aliases}`),
        };
    };

    const sectionsOut = [];
    for (const sec of layoutConfig.sections) {
        const renderedItems = [];
        for (const item of sec.items || []) {
            if (item.kind === "shortcut") {
                const sc = resolveShortcut(item);
                if (sc) {
                    renderedItems.push(sc);
                }
            } else if (item.kind === "folder") {
                const kids = (item.children || []).map(resolveShortcut).filter(Boolean);
                if (!kids.length && !editMode) {
                    continue;
                }
                const folderPalette = item.palette || kids[0]?.palette || "office";
                const folderLabel = item.label || "Nhóm ứng dụng";
                renderedItems.push({
                    id: item.id,
                    key: item.id,
                    kind: "folder",
                    label: folderLabel,
                    displayLabel: folderLabel,
                    gridLabel: folderLabel,
                    icon: item.icon || "",
                    gridIcon: item.icon || "folder",
                    palette: folderPalette,
                    customPalette: item.palette || "",
                    size: item.size || "md",
                    visibleCount: kids.length,
                    previewChildren: kids.slice(0, 4),
                    children: kids,
                    search: normalizeSearch(`${folderLabel} ${kids.map((k) => k.displayLabel).join(" ")}`),
                });
            }
        }
        if (renderedItems.length || editMode) {
            sectionsOut.push({
                id: sec.id,
                title: sec.title || "",
                items: renderedItems,
            });
        }
    }
    return sectionsOut;
}

/**
 * Augment search entries so renamed Home shortcuts are searchable by BOTH custom Home label
 * AND original catalog name without duplicating existing entries.
 */
export function augmentSearchWithHomeCustomLabels(baseSearchItems, renderedSections) {
    if (!Array.isArray(renderedSections) || !renderedSections.length) {
        return baseSearchItems || [];
    }
    const shortcuts = [];
    for (const sec of renderedSections) {
        for (const item of sec.items || []) {
            if (item.kind === "shortcut" && !item.unavailable) {
                shortcuts.push({ item, folderName: "" });
            } else if (item.kind === "folder") {
                for (const child of item.children || []) {
                    if (!child.unavailable) {
                        shortcuts.push({ item: child, folderName: item.displayLabel });
                    }
                }
            }
        }
    }
    const byXmlid = new Map();
    const extraRenamed = [];
    for (const { item, folderName } of shortcuts) {
        const extraTokens = normalizeSearch(
            `${item.displayLabel} ${item.originalLabel} ${folderName}`
        );
        if (item.xmlid) {
            byXmlid.set(item.xmlid, { item, folderName, extraTokens });
        }
        if (item.label && item.label !== item.originalLabel) {
            extraRenamed.push({
                ...item,
                key: `home-custom-${item.id}`,
                name: item.displayLabel,
                label: item.displayLabel,
                categoryLabel: folderName ? `Trang chủ › ${folderName}` : `Trang chủ (${item.originalLabel})`,
                hint: item.originalLabel,
                search: extraTokens,
            });
        }
    }

    const enrichedBase = (baseSearchItems || []).map((entry) => {
        const match = entry.xmlid && byXmlid.get(entry.xmlid);
        if (!match) {
            return entry;
        }
        return {
            ...entry,
            search: `${entry.search || ""} ${match.extraTokens}`.trim(),
        };
    });

    return [...extraRenamed, ...enrichedBase];
}
