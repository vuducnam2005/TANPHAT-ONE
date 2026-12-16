import { Component, computed, onMounted, onWillDestroy, signal, t, useOnChange, useProps } from "@odoo/owl";
import { InlineErrors } from "../validation/inline_errors";
import { normalizeSearch } from "./home_catalog";
import { validateClientText } from "./home_layout_utils";

export class TpHomeTileInspector extends Component {
    static template = "tp_web_home.TpHomeTileInspector";
    static components = { InlineErrors };

    props = useProps({
        item: t.any().optional(),
        isChild: t.boolean().optional(),
        parentFolderId: t.string().optional(),
        folders: t.any().optional(),
        sections: t.any().optional(),
        meta: t.any().optional(),
        onClose: t.function(),
        onSave: t.function(),
        onResetDisplay: t.function(),
        onMoveToFolder: t.function().optional(),
        onExtractToMain: t.function().optional(),
        onMoveToSection: t.function().optional(),
        onMoveStep: t.function().optional(),
        onRemove: t.function(),
    });

    labelDraft = signal("");
    iconDraft = signal("");
    paletteDraft = signal("");
    sizeDraft = signal("md");
    iconQuery = signal("");
    errors = signal([]);
    labelInputRef = signal.ref();

    icons = computed(() => {
        const all = this.props.meta?.icons || [];
        const q = normalizeSearch(this.iconQuery());
        if (!q) {
            return all;
        }
        return all.filter((i) => normalizeSearch(`${i.label} ${i.key}`).includes(q));
    });

    palettes = computed(() => this.props.meta?.palettes || []);
    sizes = computed(() => this.props.meta?.sizes || [
        { key: "sm", label: "Nhỏ", hint: "Gọn nhẹ" },
        { key: "md", label: "Vừa", hint: "Tiêu chuẩn" },
        { key: "lg", label: "Lớn", hint: "Rộng 2 cột" },
    ]);

    previewLabel = computed(() => {
        const custom = this.labelDraft().trim();
        if (custom) {
            return custom;
        }
        return this.props.item?.originalLabel || this.props.item?.displayLabel || "Ứng dụng";
    });

    previewIcon = computed(() => this.iconDraft() || this.props.item?.gridIcon || "grid-four");
    previewPalette = computed(() => this.paletteDraft() || this.props.item?.palette || "office");

    setup() {
        this._onKeyDown = (ev) => {
            if (this.props.item && ev.key === "Escape") {
                ev.preventDefault();
                ev.stopPropagation();
                this.props.onClose();
            }
        };

        useOnChange(
            () => [this.props.item?.id || ""],
            (id) => {
                const it = this.props.item;
                if (id && it) {
                    this.labelDraft.set(it.kind === "folder" ? (it.displayLabel || "") : (it.label || ""));
                    this.iconDraft.set(it.icon || "");
                    this.paletteDraft.set(it.customPalette || "");
                    this.sizeDraft.set(it.size || "md");
                    this.iconQuery.set("");
                    this.errors.set([]);
                    requestAnimationFrame(() => this.labelInputRef()?.focus?.());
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

    onLabelInput(ev) {
        this.labelDraft.set(ev.target.value);
        if (this.errors().length) {
            this.errors.set([]);
        }
    }

    onSubmit(ev) {
        ev?.preventDefault?.();
        const it = this.props.item;
        if (!it) {
            return;
        }
        const required = it.kind === "folder";
        const check = validateClientText(this.labelDraft(), {
            label: required ? "Tên nhóm" : "Tên hiển thị",
            required,
        });
        if (!check.ok) {
            this.errors.set([
                {
                    id: "tile_label",
                    label: required ? "Tên nhóm" : "Tên hiển thị",
                    location: "Tùy chỉnh thẻ",
                    message: check.message,
                },
            ]);
            return;
        }
        this.errors.set([]);
        this.props.onSave(it.id, {
            label: check.value,
            icon: this.iconDraft(),
            palette: this.paletteDraft(),
            size: this.sizeDraft(),
        });
    }

    onResetClick() {
        const it = this.props.item;
        if (!it) {
            return;
        }
        this.labelDraft.set(it.kind === "folder" ? (it.displayLabel || "Nhóm ứng dụng") : "");
        this.iconDraft.set("");
        this.paletteDraft.set("");
        this.sizeDraft.set("md");
        this.errors.set([]);
        this.props.onResetDisplay(it.id);
    }

    onSelectFolderChange(ev) {
        const folderId = ev.target.value;
        if (!folderId || !this.props.item) {
            return;
        }
        this.props.onMoveToFolder?.(this.props.item.id, folderId);
    }

    onSelectSectionChange(ev) {
        const secId = ev.target.value;
        if (!secId || !this.props.item) {
            return;
        }
        this.props.onMoveToSection?.(this.props.item.id, secId);
    }
}
