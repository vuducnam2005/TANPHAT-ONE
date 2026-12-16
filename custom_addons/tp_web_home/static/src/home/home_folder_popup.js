import { Component, computed, onMounted, onWillDestroy, signal, t, useOnChange, useProps } from "@odoo/owl";
import { InlineErrors } from "../validation/inline_errors";
import { isModifiedNavClick } from "../navigation/nav_open";
import { validateClientText } from "./home_layout_utils";

export class TpHomeFolderPopup extends Component {
    static template = "tp_web_home.TpHomeFolderPopup";
    static components = { InlineErrors };

    props = useProps({
        folder: t.any().optional(),
        anchorRect: t.any().optional(),
        editMode: t.boolean().optional(),
        draggingItemId: t.string().optional(),
        onClose: t.function(),
        onActivateChild: t.function(),
        onRenameFolder: t.function().optional(),
        onStartChildDrag: t.function().optional(),
        onMoveChild: t.function().optional(),
        onExtractChild: t.function().optional(),
        onRemoveChild: t.function().optional(),
        onOpenChildInspector: t.function().optional(),
        onOpenFolderInspector: t.function().optional(),
        onDissolveFolder: t.function().optional(),
        onOpenAddToFolder: t.function().optional(),
    });

    nameDraft = signal("");
    nameErrors = signal([]);
    confirmDissolve = signal(false);
    closeBtnRef = signal.ref();
    panelRef = signal.ref();

    transformOrigin = computed(() => {
        const r = this.props.anchorRect;
        if (!r || typeof window === "undefined") {
            return "50% 50%";
        }
        const cx = r.left + r.width / 2;
        const cy = r.top + r.height / 2;
        const px = Math.max(10, Math.min(90, Math.round((cx / Math.max(1, window.innerWidth)) * 100)));
        const py = Math.max(10, Math.min(90, Math.round((cy / Math.max(1, window.innerHeight)) * 100)));
        return `${px}% ${py}%`;
    });

    setup() {
        this._onDocKeyDown = (ev) => {
            if (!this.props.folder) {
                return;
            }
            if (ev.key === "Escape") {
                ev.preventDefault();
                ev.stopPropagation();
                if (this.confirmDissolve()) {
                    this.confirmDissolve.set(false);
                } else {
                    this.props.onClose();
                }
            }
        };

        useOnChange(
            () => [this.props.folder?.id || "", this.props.folder?.displayLabel || ""],
            (id, label) => {
                if (id) {
                    this.nameDraft.set(label || "");
                    this.nameErrors.set([]);
                    this.confirmDissolve.set(false);
                    requestAnimationFrame(() => {
                        this.closeBtnRef()?.focus?.();
                    });
                }
            }
        );

        onMounted(() => {
            document.addEventListener("keydown", this._onDocKeyDown, true);
        });

        onWillDestroy(() => {
            document.removeEventListener("keydown", this._onDocKeyDown, true);
        });
    }

    onNameInput(ev) {
        this.nameDraft.set(ev.target.value);
        if (this.nameErrors().length) {
            this.nameErrors.set([]);
        }
    }

    onCommitName() {
        const folder = this.props.folder;
        if (!folder) {
            return;
        }
        const res = validateClientText(this.nameDraft(), { label: "Tên nhóm", required: true });
        if (!res.ok) {
            this.nameErrors.set([{ id: "folder_name", label: "Tên nhóm", location: "Nhóm ứng dụng", message: res.message }]);
            return;
        }
        this.nameErrors.set([]);
        if (res.value !== folder.displayLabel) {
            this.props.onRenameFolder?.(folder.id, res.value);
        }
    }

    onNameKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.onCommitName();
        }
    }

    onChildClick(ev, child) {
        if (this.props.editMode) {
            ev.preventDefault();
            this.props.onOpenChildInspector?.(child, this.props.folder.id);
            return;
        }
        if ((child?.menu || child?.navLeaf) && isModifiedNavClick(ev)) {
            return;
        }
        ev.preventDefault();
        this.props.onActivateChild(child);
    }

    onChildPointerDown(ev, child, idx, fromHandle = false) {
        if (!this.props.editMode) {
            return;
        }
        this.props.onStartChildDrag?.(ev, {
            sourceType: "folder_child",
            kind: "shortcut",
            itemId: child.id,
            folderId: this.props.folder.id,
            index: idx,
            label: child.displayLabel,
            palette: child.palette,
            fromHandle,
            originEl: ev.currentTarget.closest?.(".tp-folder-child-card") || ev.currentTarget,
        });
    }

    onConfirmDissolveClick() {
        if (!this.props.folder) {
            return;
        }
        this.confirmDissolve.set(false);
        this.props.onDissolveFolder?.(this.props.folder.id);
    }
}
