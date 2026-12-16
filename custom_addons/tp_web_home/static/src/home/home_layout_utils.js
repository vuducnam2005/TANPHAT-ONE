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

// =========================================================================
// HOME-LAYOUT-EDIT-002: Whole-Home Editing Helpers (Banner, KPI Bar, 6 Blocks)
// =========================================================================
export const DEFAULT_KPI_THEMES = [
    { key: "blue", label: "Xanh dương", swatch: "#4E7DE8", tint: "#EAF2FE" },
    { key: "purple", label: "Tím", swatch: "#9464D8", tint: "#F2EBFE" },
    { key: "green", label: "Xanh lá", swatch: "#47A76A", tint: "#ECF8F2" },
    { key: "amber", label: "Hổ phách", swatch: "#E8AA40", tint: "#FEF6EC" },
    { key: "teal", label: "Ngọc lục bảo", swatch: "#0F766E", tint: "#E8F7F4" },
    { key: "rose", label: "Đỏ san hô", swatch: "#D9536F", tint: "#FDF0F2" },
    { key: "indigo", label: "Xanh chàm", swatch: "#4353B8", tint: "#EEEEFD" },
    { key: "slate", label: "Xám ghi", swatch: "#475569", tint: "#EEF2F7" },
];

export const DEFAULT_KPI_CARD_DEFS = [
    { key: "hr", label: "Nhân sự", scope: "admin", default_theme: "blue", default_icon: "kpi-hr" },
    { key: "requests", label: "Yêu cầu phê duyệt", scope: "both", default_theme: "purple", default_icon: "kpi-requests" },
    { key: "tasks", label: "Công việc", scope: "admin", default_theme: "green", default_icon: "kpi-tasks" },
    { key: "announcements", label: "Thông báo", scope: "both", default_theme: "amber", default_icon: "kpi-bell" },
    { key: "emp_tasks", label: "Việc chưa hoàn thành", scope: "employee", default_theme: "blue", default_icon: "kpi-tasks" },
    { key: "emp_attendance", label: "Chấm công hôm nay", scope: "employee", default_theme: "amber", default_icon: "clock" },
    { key: "emp_calendar", label: "Lịch hẹn hôm nay", scope: "employee", default_theme: "green", default_icon: "calendar" },
];

export const DEFAULT_BLOCK_DEFS = [
    { key: "banner", label: "Banner thương hiệu", default_span: "full", required: false, full_only: true },
    { key: "kpi_bar", label: "Thanh thẻ chỉ số (KPI)", default_span: "full", required: false, full_only: true },
    { key: "apps", label: "Ứng dụng", default_span: "wide", required: true, full_only: false },
    { key: "agenda", label: "Công việc hôm nay", default_span: "narrow", required: false, full_only: false },
    { key: "bar_chart", label: "Tình hình công việc", default_span: "wide", required: false, full_only: false },
    { key: "donut_chart", label: "Tỷ lệ công việc", default_span: "narrow", required: false, full_only: false },
];

const BLOCK_DEF_BY_KEY = Object.fromEntries(DEFAULT_BLOCK_DEFS.map((b) => [b.key, b]));
const KPI_DEF_BY_KEY = Object.fromEntries(DEFAULT_KPI_CARD_DEFS.map((k) => [k.key, k]));

export function defaultBannerConfig() {
    return { visible: true, style: "full", title: "", subtitle: "" };
}

export function defaultKpiBarConfig() {
    return {
        visible: true,
        columns: 0,
        size: "md",
        items: DEFAULT_KPI_CARD_DEFS.map((d) => ({
            key: d.key,
            visible: true,
            label: "",
            icon: "",
            theme: "",
        })),
    };
}

export function defaultBlocksConfig() {
    return DEFAULT_BLOCK_DEFS.map((b) => {
        const out = {
            key: b.key,
            visible: true,
            span: b.default_span,
            title: "",
            show_subtitle: true,
        };
        if (b.key === "bar_chart") {
            out.default_period = "";
        }
        if (b.key === "agenda") {
            out.max_items = 0;
        }
        return out;
    });
}

/**
 * Guarantee v1 or partial configs always carry normalized `banner`, `kpi_bar`, and 6-block `blocks`.
 */
export function ensureWholeHomeConfig(cfg) {
    const next = deepClone(cfg || {});
    const bDef = defaultBannerConfig();
    next.banner = {
        visible: next.banner?.visible !== false,
        style: next.banner?.style === "compact" ? "compact" : "full",
        title: typeof next.banner?.title === "string" ? next.banner.title : bDef.title,
        subtitle: typeof next.banner?.subtitle === "string" ? next.banner.subtitle : bDef.subtitle,
    };

    const rawKpi = next.kpi_bar || {};
    const seenKpi = new Set();
    const kpiItems = [];
    for (const it of rawKpi.items || []) {
        if (it?.key && KPI_DEF_BY_KEY[it.key] && !seenKpi.has(it.key)) {
            seenKpi.add(it.key);
            kpiItems.push({
                key: it.key,
                visible: it.visible !== false,
                label: typeof it.label === "string" ? it.label : "",
                icon: typeof it.icon === "string" ? it.icon : "",
                theme: typeof it.theme === "string" ? it.theme : "",
            });
        }
    }
    for (const d of DEFAULT_KPI_CARD_DEFS) {
        if (!seenKpi.has(d.key)) {
            kpiItems.push({ key: d.key, visible: true, label: "", icon: "", theme: "" });
        }
    }
    next.kpi_bar = {
        visible: rawKpi.visible !== false,
        columns: [0, 2, 3, 4].includes(Number(rawKpi.columns)) ? Number(rawKpi.columns) : 0,
        size: ["sm", "md", "lg"].includes(rawKpi.size) ? rawKpi.size : "md",
        items: kpiItems,
    };

    const rawBlocks = Array.isArray(next.blocks) ? next.blocks : [];
    const seenBlk = new Set();
    const normBlocks = [];
    for (const rb of rawBlocks) {
        const def = rb?.key && BLOCK_DEF_BY_KEY[rb.key];
        if (!def || seenBlk.has(def.key)) {
            continue;
        }
        seenBlk.add(def.key);
        const entry = {
            key: def.key,
            visible: def.required ? true : rb.visible !== false,
            span: def.full_only ? "full" : (rb.span || def.default_span),
            title: typeof rb.title === "string" ? rb.title : "",
            show_subtitle: rb.show_subtitle !== false,
        };
        if (def.key === "bar_chart") {
            entry.default_period = rb.default_period || "";
        }
        if (def.key === "agenda") {
            entry.max_items = Number(rb.max_items || 0);
        }
        normBlocks.push(entry);
    }
    const missingTop = [];
    for (const tk of ["banner", "kpi_bar"]) {
        if (!seenBlk.has(tk)) {
            seenBlk.add(tk);
            missingTop.push({
                key: tk,
                visible: tk === "banner" ? next.banner.visible : next.kpi_bar.visible,
                span: "full",
                title: "",
                show_subtitle: true,
            });
        }
    }
    const finalBlocks = [...missingTop, ...normBlocks];
    for (const def of DEFAULT_BLOCK_DEFS) {
        if (!seenBlk.has(def.key)) {
            const entry = {
                key: def.key,
                visible: true,
                span: def.default_span,
                title: "",
                show_subtitle: true,
            };
            if (def.key === "bar_chart") entry.default_period = "";
            if (def.key === "agenda") entry.max_items = 0;
            finalBlocks.push(entry);
        }
    }
    for (const blk of finalBlocks) {
        if (blk.key === "banner") next.banner.visible = blk.visible !== false;
        if (blk.key === "kpi_bar") next.kpi_bar.visible = blk.visible !== false;
    }
    next.schema_version = 2;
    next.blocks = finalBlocks;
    return next;
}

export function updateBannerConfig(config, patch) {
    const next = ensureWholeHomeConfig(config);
    next.banner = { ...next.banner, ...patch };
    if ("visible" in patch) {
        const blk = next.blocks.find((b) => b.key === "banner");
        if (blk) {
            blk.visible = Boolean(patch.visible);
        }
    }
    return next;
}

export function updateKpiBarConfig(config, patch) {
    const next = ensureWholeHomeConfig(config);
    next.kpi_bar = { ...next.kpi_bar, ...patch };
    if ("visible" in patch) {
        const blk = next.blocks.find((b) => b.key === "kpi_bar");
        if (blk) {
            blk.visible = Boolean(patch.visible);
        }
    }
    return next;
}

export function updateKpiCardMeta(config, key, patch) {
    const next = ensureWholeHomeConfig(config);
    const it = next.kpi_bar.items.find((k) => k.key === key);
    if (it) {
        Object.assign(it, patch);
    }
    return next;
}

/**
 * Reorder a KPI card relative to another target KPI key (`side`: "before" | "after") or index delta.
 */
export function reorderKpiCardRelative(config, sourceKey, targetKey, side = "before") {
    const next = ensureWholeHomeConfig(config);
    if (!sourceKey || !targetKey || sourceKey === targetKey) {
        return next;
    }
    const items = next.kpi_bar.items;
    const srcIdx = items.findIndex((i) => i.key === sourceKey);
    if (srcIdx < 0) {
        return next;
    }
    const [moved] = items.splice(srcIdx, 1);
    const dstIdx = items.findIndex((i) => i.key === targetKey);
    if (dstIdx < 0) {
        items.push(moved);
        return next;
    }
    const insertAt = side === "after" ? dstIdx + 1 : dstIdx;
    items.splice(insertAt, 0, moved);
    return next;
}

export function moveKpiCardStep(config, key, delta, visibleKeys = null) {
    const next = ensureWholeHomeConfig(config);
    const items = next.kpi_bar.items;
    const filtered = visibleKeys
        ? items.filter((i) => visibleKeys.includes(i.key))
        : items;
    const vIdx = filtered.findIndex((i) => i.key === key);
    const swapIdx = vIdx + delta;
    if (vIdx < 0 || swapIdx < 0 || swapIdx >= filtered.length) {
        return next;
    }
    const targetKey = filtered[swapIdx].key;
    return reorderKpiCardRelative(next, key, targetKey, delta > 0 ? "after" : "before");
}

export function updateHomeBlock(config, blockKey, patch) {
    const next = ensureWholeHomeConfig(config);
    const def = BLOCK_DEF_BY_KEY[blockKey];
    const blk = next.blocks.find((b) => b.key === blockKey);
    if (!blk || !def) {
        return next;
    }
    Object.assign(blk, patch);
    if (def.required) {
        blk.visible = true;
    }
    if (def.full_only) {
        blk.span = "full";
    }
    if (blockKey === "banner" && "visible" in patch) {
        next.banner.visible = Boolean(blk.visible);
    }
    if (blockKey === "kpi_bar" && "visible" in patch) {
        next.kpi_bar.visible = Boolean(blk.visible);
    }
    return next;
}

export function reorderHomeBlockRelative(config, sourceKey, targetKey, side = "before") {
    const next = ensureWholeHomeConfig(config);
    if (!sourceKey || !targetKey || sourceKey === targetKey) {
        return next;
    }
    const blocks = next.blocks;
    const srcIdx = blocks.findIndex((b) => b.key === sourceKey);
    if (srcIdx < 0) {
        return next;
    }
    const [moved] = blocks.splice(srcIdx, 1);
    const dstIdx = blocks.findIndex((b) => b.key === targetKey);
    if (dstIdx < 0) {
        blocks.push(moved);
        return next;
    }
    const insertAt = side === "after" ? dstIdx + 1 : dstIdx;
    blocks.splice(insertAt, 0, moved);
    return next;
}

export function moveHomeBlockStep(config, blockKey, delta) {
    const next = ensureWholeHomeConfig(config);
    const idx = next.blocks.findIndex((b) => b.key === blockKey);
    const target = idx + delta;
    if (idx < 0 || target < 0 || target >= next.blocks.length) {
        return next;
    }
    const [moved] = next.blocks.splice(idx, 1);
    next.blocks.splice(target, 0, moved);
    return next;
}

/**
 * Project company `kpi_bar` config onto live backend cards without ever altering
 * backend counts, formulas, drilldowns, or role-based card authorization!
 */
export function applyKpiLayoutToCards(rawCards, kpiBarConfig) {
    const list = Array.isArray(rawCards) ? rawCards : [];
    const cfgItems = Array.isArray(kpiBarConfig?.items) ? kpiBarConfig.items : [];
    if (!cfgItems.length) {
        return { visibleCards: list, hiddenCards: [] };
    }
    const orderIdx = new Map();
    const cfgByKey = new Map();
    cfgItems.forEach((it, idx) => {
        orderIdx.set(it.key, idx);
        cfgByKey.set(it.key, it);
    });

    const decorated = list.map((card, origIdx) => {
        const cfg = cfgByKey.get(card.key) || null;
        const originalLabel = card.originalLabel || card.label;
        const displayLabel = (cfg?.label || "").trim() || originalLabel;
        const theme = (cfg?.theme || "").trim() || card.theme || "blue";
        const iconName = (cfg?.icon || "").trim() || card.iconName || "kpi-hr";
        return {
            ...card,
            originalLabel,
            label: displayLabel,
            customLabel: cfg?.label || "",
            theme,
            customTheme: cfg?.theme || "",
            iconName,
            customIcon: cfg?.icon || "",
            kpiVisible: cfg ? cfg.visible !== false : true,
            _sortOrder: orderIdx.has(card.key) ? orderIdx.get(card.key) : 100 + origIdx,
        };
    });

    decorated.sort((a, b) => a._sortOrder - b._sortOrder);
    return {
        visibleCards: decorated.filter((c) => c.kpiVisible),
        hiddenCards: decorated.filter((c) => !c.kpiVisible),
    };
}

export function collectHiddenWholeHomeItems(config) {
    const norm = ensureWholeHomeConfig(config);
    const hiddenBlocks = norm.blocks
        .filter((b) => !b.visible)
        .map((b) => ({
            kind: "block",
            key: b.key,
            label: b.title || BLOCK_DEF_BY_KEY[b.key]?.label || b.key,
        }));
    const hiddenKpis = norm.kpi_bar.items
        .filter((k) => !k.visible)
        .map((k) => ({
            kind: "kpi",
            key: k.key,
            label: k.label || KPI_DEF_BY_KEY[k.key]?.label || k.key,
            scope: KPI_DEF_BY_KEY[k.key]?.scope || "both",
        }));
    return {
        hiddenBlocks,
        hiddenKpis,
        total: hiddenBlocks.length + hiddenKpis.length,
    };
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
