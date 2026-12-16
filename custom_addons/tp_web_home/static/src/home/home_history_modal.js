import { Component, onMounted, onWillDestroy, t, useProps } from "@odoo/owl";

export class TpHomeHistoryModal extends Component {
    static template = "tp_web_home.TpHomeHistoryModal";

    props = useProps({
        open: t.boolean(),
        history: t.any(),
        loading: t.boolean().optional(),
        previewData: t.any().optional(),
        onClose: t.function(),
        onPreview: t.function(),
        onClosePreview: t.function(),
        onRestore: t.function(),
    });

    setup() {
        this._onKeyDown = (ev) => {
            if (this.props.open && ev.key === "Escape") {
                ev.preventDefault();
                ev.stopPropagation();
                if (this.props.previewData) {
                    this.props.onClosePreview();
                } else {
                    this.props.onClose();
                }
            }
        };
        onMounted(() => document.addEventListener("keydown", this._onKeyDown, true));
        onWillDestroy(() => document.removeEventListener("keydown", this._onKeyDown, true));
    }
}
