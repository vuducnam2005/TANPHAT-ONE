import { describe, expect, test } from "@odoo/hoot";
import {
    addCatalogShortcut,
    applyKpiLayoutToCards,
    augmentSearchWithHomeCustomLabels,
    collectHiddenWholeHomeItems,
    createFolderWithTargets,
    createNewSectionWithItem,
    dissolveFolder,
    ensureWholeHomeConfig,
    mergeItemIntoTarget,
    moveHomeBlockStep,
    moveItemToSection,
    removeItem,
    reorderFolderChild,
    reorderHomeBlockRelative,
    reorderKpiCardRelative,
    updateBannerConfig,
    updateHomeBlock,
    updateItemMeta,
    updateKpiCardMeta,
    validateClientText,
} from "@tp_web_home/home/home_layout_utils";

function sampleConfig() {
    return {
        schema_version: 1,
        grid: { columns: 0, density: "comfortable", icon_scale: "md", default_tile_size: "md" },
        sections: [
            {
                id: "sec_main",
                title: "",
                items: [
                    { id: "item_hr", kind: "shortcut", target_key: "nav_group:hr_admin", label: "", icon: "", palette: "", size: "md" },
                    { id: "item_office", kind: "shortcut", target_key: "nav_group:office", label: "", icon: "", palette: "", size: "md" },
                    { id: "item_equip", kind: "shortcut", target_key: "nav_group:equipment", label: "", icon: "", palette: "", size: "md" },
                ],
            },
        ],
        blocks: [
            { key: "apps", visible: true, span: "wide" },
            { key: "agenda", visible: true, span: "narrow" },
            { key: "bar_chart", visible: true, span: "wide" },
            { key: "donut_chart", visible: true, span: "narrow" },
        ],
    };
}

describe("HOME-LAYOUT-EDIT-001 layout state helpers", () => {
    test("reorders items, creates new sections, and cleans up empty extra sections", () => {
        let cfg = sampleConfig();
        cfg = moveItemToSection(cfg, "item_equip", "sec_main", 0);
        expect(cfg.sections[0].items.map((i) => i.id)).toEqual(["item_equip", "item_hr", "item_office"]);

        cfg = createNewSectionWithItem(cfg, "item_office", "Khu vực 2");
        expect(cfg.sections.length).toBe(2);
        expect(cfg.sections[1].items.map((i) => i.id)).toEqual(["item_office"]);

        // Removing the sole item in extra section removes the orphan empty section automatically
        cfg = removeItem(cfg, "item_office");
        expect(cfg.sections.length).toBe(1);
    });

    test("creates 1-level folders, blocks nested folders, reorders children, and dissolves cleanly", () => {
        let cfg = sampleConfig();
        cfg = mergeItemIntoTarget(cfg, "item_office", "item_hr", { folderLabel: "Vận hành" });
        expect(cfg.sections[0].items.length).toBe(2);
        const fld = cfg.sections[0].items[0];
        expect(fld.kind).toBe("folder");
        expect(fld.label).toBe("Vận hành");
        expect(fld.children.map((c) => c.id)).toEqual(["item_hr", "item_office"]);

        // Adding another shortcut into existing folder works
        cfg = mergeItemIntoTarget(cfg, "item_equip", fld.id);
        expect(cfg.sections[0].items[0].children.map((c) => c.id)).toEqual(["item_hr", "item_office", "item_equip"]);

        // Reordering child inside folder works
        cfg = reorderFolderChild(cfg, fld.id, "item_equip", 0);
        expect(cfg.sections[0].items[0].children.map((c) => c.id)).toEqual(["item_equip", "item_hr", "item_office"]);

        // Attempt to merge a folder into another folder is strictly ignored (1-level rule)
        const { config: withSecond, folderId: fld2 } = createFolderWithTargets(cfg, {
            label: "Nhóm 2",
            targetKeys: ["nav_group:crm"],
        });
        const afterBadNested = mergeItemIntoTarget(withSecond, fld.id, fld2);
        expect(afterBadNested.sections[0].items.length).toBe(2);

        // Dissolving folder unpacks all children back onto the main grid
        const dissolved = dissolveFolder(cfg, fld.id);
        expect(dissolved.sections[0].items.map((i) => i.id)).toEqual(["item_equip", "item_hr", "item_office"]);
        expect(dissolved.sections[0].items.every((i) => i.kind === "shortcut")).toBe(true);
    });

    test("prevents duplicate target_key when pinning and validates plain text labels", () => {
        let cfg = sampleConfig();
        const dup = addCatalogShortcut(cfg, { target_key: "nav_group:hr_admin", label: "Nhân sự" });
        expect(dup.sections[0].items.length).toBe(3);

        const added = addCatalogShortcut(cfg, { target_key: "nav_section:hr_admin:attendance", label: "Chấm công" });
        expect(added.sections[0].items.length).toBe(4);

        const updated = updateItemMeta(added, "item_equip", { label: "Tài sản công ty", size: "lg" });
        expect(updated.sections[0].items[2].label).toBe("Tài sản công ty");
        expect(updated.sections[0].items[2].size).toBe("lg");

        expect(validateClientText("<script>alert(1)</script>").ok).toBe(false);
        expect(validateClientText("javascript:void(0)").ok).toBe(false);
        expect(validateClientText("   ", { required: true }).ok).toBe(false);
        expect(validateClientText("Quản trị vận hành").ok).toBe(true);
    });

    test("renamed Home shortcuts stay searchable by both new custom label and original name", () => {
        const base = [
            { key: "nav-equipment", xmlid: "tp_equipment.menu_root", name: "Kho thiết bị", search: "kho thiet bi" },
        ];
        const sections = [
            {
                id: "sec_main",
                title: "",
                items: [
                    {
                        id: "item_equip",
                        kind: "shortcut",
                        xmlid: "tp_equipment.menu_root",
                        label: "Tài sản nội bộ",
                        displayLabel: "Tài sản nội bộ",
                        originalLabel: "Kho thiết bị",
                        unavailable: false,
                    },
                ],
            },
        ];
        const out = augmentSearchWithHomeCustomLabels(base, sections);
        expect(out.some((x) => x.name === "Tài sản nội bộ" && x.search.includes("tai san noi bo"))).toBe(true);
        expect(out.some((x) => x.xmlid === "tp_equipment.menu_root" && x.search.includes("kho thiet bi"))).toBe(true);
    });

    test("whole-home helpers edit banner, KPI cards, and all 6 blocks safely without dropping backend counts", () => {
        const cfg = ensureWholeHomeConfig(sampleConfig());
        expect(cfg.blocks.map((b) => b.key)).toEqual([
            "banner",
            "kpi_bar",
            "apps",
            "agenda",
            "bar_chart",
            "donut_chart",
        ]);

        let next = updateBannerConfig(cfg, { style: "compact", title: "Điều hành TPD" });
        expect(next.banner.style).toBe("compact");
        expect(next.banner.title).toBe("Điều hành TPD");

        next = reorderKpiCardRelative(next, "announcements", "hr", "before");
        next = updateKpiCardMeta(next, "announcements", { label: "Tin nóng", theme: "rose" });
        next = updateKpiCardMeta(next, "tasks", { visible: false });
        const rawCards = [
            { key: "hr", label: "Nhân sự", count: 52, theme: "blue", iconName: "kpi-hr" },
            { key: "requests", label: "Yêu cầu phê duyệt", count: 3, theme: "purple", iconName: "kpi-requests" },
            { key: "tasks", label: "Công việc", count: 9, theme: "green", iconName: "kpi-tasks" },
            { key: "announcements", label: "Thông báo", count: 2, theme: "amber", iconName: "kpi-bell" },
        ];
        const proj = applyKpiLayoutToCards(rawCards, next.kpi_bar);
        expect(proj.visibleCards.map((c) => c.key)).toEqual(["announcements", "hr", "requests"]);
        expect(proj.visibleCards[0].label).toBe("Tin nóng");
        expect(proj.visibleCards[0].theme).toBe("rose");
        expect(proj.visibleCards[0].count).toBe(2);
        expect(proj.hiddenCards.map((c) => c.key)).toEqual(["tasks"]);

        next = reorderHomeBlockRelative(next, "bar_chart", "apps", "before");
        next = updateHomeBlock(next, "bar_chart", { title: "Tiến độ tuần", span: "full" });
        next = updateHomeBlock(next, "agenda", { visible: false });
        next = updateHomeBlock(next, "apps", { visible: false }); // required -> remains true
        expect(next.blocks.find((b) => b.key === "apps").visible).toBe(true);
        expect(next.blocks.find((b) => b.key === "bar_chart").title).toBe("Tiến độ tuần");
        expect(next.blocks.findIndex((b) => b.key === "bar_chart") < next.blocks.findIndex((b) => b.key === "apps")).toBe(true);

        next = moveHomeBlockStep(next, "banner", 1);
        expect(next.blocks[0].key).toBe("kpi_bar");
        const hidden = collectHiddenWholeHomeItems(next);
        expect(hidden.total).toBe(2);
    });
});
