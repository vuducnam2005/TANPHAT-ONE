import { Component, computed, onMounted, onWillDestroy, signal, t, useOnChange, useProps } from "@odoo/owl";
import { InlineErrors } from "../validation/inline_errors";
import { normalizeSearch } from "./home_catalog";
import {
    DEFAULT_BLOCK_DEFS,
    DEFAULT_KPI_CARD_DEFS,
    DEFAULT_KPI_THEMES,
    validateClientText,
} from "./home_layout_utils";

export class TpHomeSectionInspector extends Component {
    static template = "tp_web_home.TpHomeSectionInspector";
    static components = { InlineErrors };

    props = useProps({
        // target: null | { kind: "kpi_card"|"kpi_bar"|"banner"|"block", key: string }
        target: t.any().optional(),
        draftConfig: t.any().optional(),
        liveKpiCard: t.any().optional(),
        meta: t.any().optional(),
        onClose: t.function(),
        onSaveKpiCard: t.function(),
        onSaveKpiBar: t.function(),
        onSaveBanner: t.function(),
        onSaveBlock: t.function(),
        onMoveKpiStep: t.function().optional(),
        onMoveBlockStep: t.function().optional(),
        onOpenKpiCard: t.function().optional(),
        onToggleKpiCard: t.function().optional(),
    });

    // Shared / Banner / Block / KPI Card draft signals
    titleDraft = signal("");
    subtitleDraft = signal("");
    bannerStyleDraft = signal("full");
    spanDraft = signal("wide");
    showSubtitleDraft = signal(true);
    defaultPeriodDraft = signal("");
    maxItemsDraft = signal(0);

    // KPI Card draft signals
    kpiThemeDraft = signal("");
    kpiIconDraft = signal("");
    iconQuery = signal("");

    // KPI Bar draft signals
    kpiColumnsDraft = signal(0);
    kpiSizeDraft = signal("md");

    errors = signal([]);
    firstInputRef = signal.ref();

    kpiThemes = computed(() => this.props.meta?.kpi_themes || DEFAULT_KPI_THEMES);
    kpiCardDefs = computed(() => this.props.meta?.kpi_card_defs || DEFAULT_KPI_CARD_DEFS);
    blockDefs = computed(() => this.props.meta?.blocks || DEFAULT_BLOCK_DEFS);

    icons = computed(() => {
        const list = this.props.meta?.icons || [];
        const q = normalizeSearch(this.iconQuery());
        if (!q) {
            return list;
        }
        return list.filter((ic) => normalizeSearch(`${ic.label} ${ic.key}`).includes(q));
    });

    currentKpiDef = computed(() => {
        const tgt = this.props.target;
        if (tgt?.kind !== "kpi_card") {
            return null;
        }
        return this.kpiCardDefs().find((d) => d.key === tgt.key) || null;
    });

    currentBlockDef = computed(() => {
        const tgt = this.props.target;
        if (tgt?.kind !== "block") {
            return null;
        }
        return this.blockDefs().find((d) => d.key === tgt.key) || null;
    });

    previewKpiTheme = computed(
        () =>
            this.kpiThemeDraft() ||
            this.props.liveKpiCard?.theme ||
            this.currentKpiDef()?.default_theme ||
            "blue"
    );

    previewKpiIcon = computed(
        () =>
            this.kpiIconDraft() ||
            this.props.liveKpiCard?.iconName ||
            this.currentKpiDef()?.default_icon ||
            "kpi-hr"
    );

    previewKpiLabel = computed(
        () =>
            this.titleDraft().trim() ||
            this.props.liveKpiCard?.originalLabel ||
            this.currentKpiDef()?.label ||
            "Chỉ số"
    );

    kpiBarItemsForList = computed(() => {
        const items = this.props.draftConfig?.kpi_bar?.items || [];
        const defMap = Object.fromEntries(this.kpiCardDefs().map((d) => [d.key, d]));
        return items.map((it) => {
            const def = defMap[it.key] || { label: it.key, scope: "both", default_theme: "blue", default_icon: "kpi-hr" };
            return {
                ...it,
                originalLabel: def.label,
                displayLabel: it.label || def.label,
                scopeLabel: def.scope === "admin" ? "Quản trị" : def.scope === "employee" ? "Nhân viên" : "Dùng chung",
                effectiveTheme: it.theme || def.default_theme,
                effectiveIcon: it.icon || def.default_icon,
            };
        });
    });

    setup() {
        useOnChange(
            () => [this.props.target?.kind || "", this.props.target?.key || ""],
            (kind, key) => {
                if (!kind) {
                    return;
                }
                const cfg = this.props.draftConfig || {};
                this.errors.set([]);
                this.iconQuery.set("");

                if (kind === "banner") {
                    const b = cfg.banner || {};
                    this.bannerStyleDraft.set(b.style === "compact" ? "compact" : "full");
                    this.titleDraft.set(b.title || "");
                    this.subtitleDraft.set(b.subtitle || "");
                } else if (kind === "kpi_card") {
                    const item = (cfg.kpi_bar?.items || []).find((i) => i.key === key) || {};
                    this.titleDraft.set(item.label || "");
                    this.kpiThemeDraft.set(item.theme || "");
                    this.kpiIconDraft.set(item.icon || "");
                } else if (kind === "kpi_bar") {
                    const kb = cfg.kpi_bar || {};
                    this.kpiColumnsDraft.set(Number(kb.columns || 0));
                    this.kpiSizeDraft.set(kb.size || "md");
                } else if (kind === "block") {
                    const blk = (cfg.blocks || []).find((b) => b.key === key) || {};
                    const def = this.blockDefs().find((d) => d.key === key) || {};
                    this.titleDraft.set(blk.title || "");
                    this.spanDraft.set(blk.span || def.default_span || "wide");
                    this.showSubtitleDraft.set(blk.show_subtitle !== false);
                    this.defaultPeriodDraft.set(blk.default_period || "");
                    this.maxItemsDraft.set(Number(blk.max_items || 0));
                }

                setTimeout(() => {
                    this.firstInputRef()?.focus?.();
                }, 40);
            }
        );

        this._onKeyDown = (ev) => {
            if (this.props.target && ev.key === "Escape") {
                ev.preventDefault();
                ev.stopPropagation();
                this.props.onClose();
            }
        };
        onMounted(() => document.addEventListener("keydown", this._onKeyDown));
        onWillDestroy(() => document.removeEventListener("keydown", this._onKeyDown));
    }

    onMaxItemsChange(ev) {
        this.maxItemsDraft.set(Number(ev.target.value || 0));
    }

    onResetCurrent() {
        const tgt = this.props.target;
        if (!tgt) {
            return;
        }
        this.errors.set([]);
        if (tgt.kind === "banner") {
            this.bannerStyleDraft.set("full");
            this.titleDraft.set("");
            this.subtitleDraft.set("");
        } else if (tgt.kind === "kpi_card") {
            this.titleDraft.set("");
            this.kpiThemeDraft.set("");
            this.kpiIconDraft.set("");
        } else if (tgt.kind === "kpi_bar") {
            this.kpiColumnsDraft.set(0);
            this.kpiSizeDraft.set("md");
        } else if (tgt.kind === "block") {
            const def = this.currentBlockDef() || {};
            this.titleDraft.set("");
            this.spanDraft.set(def.default_span || "wide");
            this.showSubtitleDraft.set(true);
            this.defaultPeriodDraft.set("");
            this.maxItemsDraft.set(0);
        }
    }

    onSubmit(ev) {
        ev.preventDefault();
        const tgt = this.props.target;
        if (!tgt) {
            return;
        }
        const errs = [];
        if (tgt.kind === "banner") {
            const tVal = validateClientText(this.titleDraft(), {
                fieldLabel: "Tiêu đề Banner",
                maxLen: 60,
                required: false,
            });
            const sVal = validateClientText(this.subtitleDraft(), {
                fieldLabel: "Khẩu hiệu Banner",
                maxLen: 120,
                required: false,
            });
            if (!tVal.ok) errs.push(tVal.error);
            if (!sVal.ok) errs.push(sVal.error);
            if (errs.length) {
                this.errors.set(errs);
                return;
            }
            this.props.onSaveBanner({
                style: this.bannerStyleDraft(),
                title: tVal.value,
                subtitle: sVal.value,
            });
            this.props.onClose();
            return;
        }

        if (tgt.kind === "kpi_card") {
            const lVal = validateClientText(this.titleDraft(), {
                fieldLabel: "Tiêu đề thẻ KPI",
                maxLen: 40,
                required: false,
            });
            if (!lVal.ok) {
                this.errors.set([lVal.error]);
                return;
            }
            this.props.onSaveKpiCard(tgt.key, {
                label: lVal.value,
                theme: this.kpiThemeDraft(),
                icon: this.kpiIconDraft(),
            });
            this.props.onClose();
            return;
        }

        if (tgt.kind === "kpi_bar") {
            this.props.onSaveKpiBar({
                columns: Number(this.kpiColumnsDraft() || 0),
                size: this.kpiSizeDraft() || "md",
            });
            this.props.onClose();
            return;
        }

        if (tgt.kind === "block") {
            const tVal = validateClientText(this.titleDraft(), {
                fieldLabel: "Tiêu đề khối",
                maxLen: 60,
                required: false,
            });
            if (!tVal.ok) {
                this.errors.set([tVal.error]);
                return;
            }
            const patch = {
                title: tVal.value,
                span: this.spanDraft(),
                show_subtitle: Boolean(this.showSubtitleDraft()),
            };
            if (tgt.key === "bar_chart") {
                patch.default_period = this.defaultPeriodDraft() || "";
            }
            if (tgt.key === "agenda") {
                patch.max_items = Number(this.maxItemsDraft() || 0);
            }
            this.props.onSaveBlock(tgt.key, patch);
            this.props.onClose();
        }
    }

    onHideCurrent() {
        const tgt = this.props.target;
        if (!tgt) {
            return;
        }
        if (tgt.kind === "banner") {
            this.props.onSaveBanner({ visible: false });
        } else if (tgt.kind === "kpi_bar") {
            this.props.onSaveKpiBar({ visible: false });
        } else if (tgt.kind === "kpi_card") {
            this.props.onSaveKpiCard(tgt.key, { visible: false });
        } else if (tgt.kind === "block" && tgt.key !== "apps") {
            this.props.onSaveBlock(tgt.key, { visible: false });
        }
        this.props.onClose();
    }
}
