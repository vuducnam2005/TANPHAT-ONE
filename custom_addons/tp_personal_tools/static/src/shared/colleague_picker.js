import { withRpcTimeout } from "./rpc_timeout";
import { useScope, Component, onWillDestroy, proxy, useListener, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/**
 * Shared colleague picker across Việc cá nhân, Lịch làm việc, and Trao đổi.
 * Uses `res.users.tp_search_colleagues` (active internal users + public dept/job only).
 */
export class TpColleaguePicker extends Component {
    static template = "tp_personal_tools.ColleaguePicker";
    props = useProps();

    setup() {
        this.tpScope = useScope();
        this.orm = withRpcTimeout(useService("orm"));
        this.tpIdentity = this.env.services?.tp_identity || null;
        this.debounceTimer = null;
        this.reqSeq = 0;
        this.state = proxy({
            query: "",
            open: false,
            loading: false,
            results: [],
            chipsExpanded: false,
            error: "",
        });

        useListener(window, "pointerdown", (ev) => {
            if (!this.state.open) {
                return;
            }
            if (!ev.target?.closest?.(".tp-pt-colleague-picker")) {
                this.state.open = false;
            }
        });

        onWillDestroy(() => {
            this.reqSeq++;
            if (this.debounceTimer) {
                clearTimeout(this.debounceTimer);
            }
        });
    }

    get selectedItems() {
        return this.props.selected || [];
    }

    get selectedKeyField() {
        return this.props.keyField || "user_id";
    }

    avatarUrl(url) {
        return this.tpIdentity && url ? this.tpIdentity.versionedUrl(url) : (url || "");
    }

    get visibleSelectedItems() {
        if (this.state.chipsExpanded || this.selectedItems.length <= 6) {
            return this.selectedItems;
        }
        return this.selectedItems.slice(0, 6);
    }

    get hiddenSelectedCount() {
        return Math.max(0, this.selectedItems.length - this.visibleSelectedItems.length);
    }

    toggleChipsExpanded() {
        this.state.chipsExpanded = !this.state.chipsExpanded;
    }

    isSelected(item) {
        const key = this.selectedKeyField;
        return this.selectedItems.some((s) => s[key] === item[key]);
    }

    get availableResults() {
        return this.state.results.filter((item) => !this.isSelected(item));
    }

    async fetchColleagues(q) {
        if (this.tpScope.isDestroyed()) { return; }
        const seq = ++this.reqSeq;
        this.state.loading = true;
        this.state.error = "";
        try {
            const rows = await this.orm.call("res.users", "tp_search_colleagues", [
                q || "",
                25,
                Boolean(this.props.includeSelf),
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this.reqSeq) {
                this.state.results = Array.isArray(rows) ? rows : [];
            }
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this.reqSeq) {
                this.state.error = err?.data?.message || "Không tải được đồng nghiệp. Vui lòng thử lại.";
            }
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            if (seq === this.reqSeq) {
                this.state.loading = false;
            }
        }
    }

    onFocus() {
        if (this.props.disabled) {
            return;
        }
        this.state.open = true;
        if (!this.state.results.length) {
            this.fetchColleagues(this.state.query);
        }
    }

    onInput(ev) {
        this.reqSeq++;
        this.state.query = ev.target.value || "";
        this.state.open = true;
        if (this.debounceTimer) {
            clearTimeout(this.debounceTimer);
        }
        this.debounceTimer = setTimeout(() => {
            if (this.tpScope.isDestroyed()) { return; }
            this.fetchColleagues(this.state.query);
        }, 200);
    }

    onKeydown(ev) {
        if (ev.key === "Escape" && this.state.open) {
            ev.stopPropagation();
            this.state.open = false;
        }
    }

    selectItem(item) {
        if (this.props.disabled) {
            return;
        }
        this.reqSeq++;
        clearTimeout(this.debounceTimer);
        this.state.query = "";
        if (this.props.multiple === false) {
            this.state.open = false;
            this.props.onChange?.([item]);
            return;
        }
        const next = [...this.selectedItems, item];
        this.props.onChange?.(next);
    }

    removeItem(item) {
        if (this.props.disabled) {
            return;
        }
        const key = this.selectedKeyField;
        if (this.props.lockedId && item[key] === this.props.lockedId) {
            return;
        }
        const next = this.selectedItems.filter((s) => s[key] !== item[key]);
        this.props.onChange?.(next);
    }
}
