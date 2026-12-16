import { Component, computed, onMounted, onWillDestroy, signal, t, useOnChange, useProps } from "@odoo/owl";
import { normalizeSearch } from "./home_catalog";

export class TpHomeCatalogDrawer extends Component {
    static template = "tp_web_home.TpHomeCatalogDrawer";

    props = useProps({
        open: t.boolean(),
        catalogItems: t.any(),
        pinnedTargets: t.any(),
        targetFolder: t.any().optional(),
        onClose: t.function(),
        onAddItem: t.function(),
        onStartCatalogDrag: t.function().optional(),
    });

    query = signal("");
    activeCategory = signal("all");
    showRestrictedInfo = signal(false);
    searchInputRef = signal.ref();

    categories = computed(() => {
        const items = this.props.catalogItems || [];
        const cats = new Set();
        for (const it of items) {
            if (it.can_pin) {
                cats.add(it.category || "Khác");
            }
        }
        return ["all", ...cats];
    });

    filteredItems = computed(() => {
        const items = this.props.catalogItems || [];
        const pinned = this.props.pinnedTargets instanceof Set ? this.props.pinnedTargets : new Set();
        const words = normalizeSearch(this.query()).split(" ").filter(Boolean);
        const cat = this.activeCategory();
        const showBlocked = this.showRestrictedInfo() || words.length > 0;

        return items
            .filter((it) => {
                if (!it.can_pin && !showBlocked) {
                    return false;
                }
                if (cat !== "all" && it.can_pin && it.category !== cat) {
                    return false;
                }
                if (cat !== "all" && !it.can_pin) {
                    return false;
                }
                if (words.length) {
                    const hay = ` ${normalizeSearch(`${it.label} ${it.description} ${it.category} ${it.aliases || ""}`)}`;
                    return words.every((w) => hay.includes(w));
                }
                return true;
            })
            .map((it) => ({
                ...it,
                isPinned: pinned.has(it.target_key),
            }));
    });

    unavailableCount = computed(
        () => (this.props.catalogItems || []).filter((it) => !it.can_pin).length
    );

    setup() {
        this._onKeyDown = (ev) => {
            if (this.props.open && ev.key === "Escape") {
                ev.preventDefault();
                ev.stopPropagation();
                this.props.onClose();
            }
        };

        useOnChange(
            () => [this.props.open],
            (isOpen) => {
                if (isOpen) {
                    this.query.set("");
                    this.activeCategory.set("all");
                    requestAnimationFrame(() => this.searchInputRef()?.focus?.());
                }
            }
        );

        onMounted(() => {
            document.addEventListener("keydown", this._onKeyDown, true);
        });

        onWillDestroy(() => {
            document.removeEventListener("keydown", this._onKeyDown, true);
        });
    }

    onQueryInput(ev) {
        this.query.set(ev.target.value);
    }

    onStartDrag(ev, item) {
        if (!item.can_pin || item.isPinned) {
            return;
        }
        this.props.onStartCatalogDrag?.(ev, {
            sourceType: "catalog_item",
            kind: "shortcut",
            catalogItem: item,
            itemId: `cat_${item.target_key}`,
            label: item.label,
            palette: item.palette,
            fromHandle: true,
            originEl: ev.currentTarget.closest?.(".tp-cat-row") || ev.currentTarget,
        });
    }
}
