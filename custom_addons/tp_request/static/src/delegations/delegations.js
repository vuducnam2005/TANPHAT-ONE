/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { extractErrorMessage, openRequestDetail } from "../prefs";

function defaultDateTimeRange() {
    const now = new Date();
    const end = new Date(now.getTime() + 3 * 24 * 3600 * 1000);
    const fmt = (d) =>
        `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}T${String(
            d.getHours()
        ).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    return { from: fmt(now), to: fmt(end) };
}

export class TpRequestDelegations extends Component {
    static template = "tp_request.Delegations";
    static components = { InlineErrors };
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        const def = defaultDateTimeRange();
        this.state = proxy({
            loading: true,
            error: null,
            data: null,
            activeTab: "outgoing", // 'outgoing' | 'incoming' | 'company_all'
            showCreate: false,
            saving: false,
            attempt: 0,
            fieldErrors: [],
            serverError: null,
            form: {
                delegate_id: "",
                scope_mode: "all_permitted",
                category_keys: [],
                type_ids: [],
                department_ids: [],
                date_from: def.from,
                date_to: def.to,
                reason: "",
            },
            revokeTarget: null,
            revokeReason: "",
            revokeError: "",
            actedPreview: null,
        });

        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = null;
        try {
            this.state.data = await this.orm.call("tp.request.delegation", "tp_delegation_data", []);
        } catch (err) {
            this.state.error = saveError(err, { verb: "tải danh sách ủy quyền", write: false });
        } finally {
            this.state.loading = false;
        }
    }

    get currentRows() {
        const d = this.state.data;
        if (!d) return [];
        if (this.state.activeTab === "incoming") return d.incoming || [];
        if (this.state.activeTab === "company_all") return d.company_all || [];
        return d.outgoing || [];
    }

    openCreateModal() {
        const def = defaultDateTimeRange();
        this.state.form = {
            delegate_id: "",
            scope_mode: "all_permitted",
            category_keys: [],
            type_ids: [],
            department_ids: [],
            date_from: def.from,
            date_to: def.to,
            reason: "",
        };
        this.state.attempt = 0;
        this.state.fieldErrors = [];
        this.state.serverError = null;
        this.state.showCreate = true;
    }

    toggleMulti(arrKey, val) {
        const cur = new Set(this.state.form[arrKey] || []);
        if (cur.has(val)) cur.delete(val);
        else cur.add(val);
        this.state.form[arrKey] = [...cur];
    }

    async saveDelegation() {
        if (this.state.saving) return;
        this.state.attempt += 1;
        this.state.fieldErrors = [];
        this.state.serverError = null;

        const errs = [];
        const f = this.state.form;
        if (!f.delegate_id) {
            errs.push({ id: "del_delegate", label: "Người nhận ủy quyền", location: "Thông tin ủy quyền", message: "Vui lòng chọn người nhận ủy quyền." });
        }
        if (!f.date_from || !f.date_to) {
            errs.push({ id: "del_date_from", label: "Thời hạn ủy quyền", location: "Thời gian", message: "Vui lòng nhập đầy đủ thời điểm bắt đầu và kết thúc." });
        } else if (f.date_to <= f.date_from) {
            errs.push({ id: "del_date_to", label: "Thời điểm kết thúc", location: "Thời gian", message: "Thời điểm kết thúc phải sau thời điểm bắt đầu." });
        }
        if (f.scope_mode === "categories" && !(f.category_keys || []).length) {
            errs.push({ id: "del_scope", label: "Nhóm danh mục", location: "Phạm vi", message: "Chọn ít nhất một nhóm danh mục áp dụng." });
        }
        if (f.scope_mode === "types" && !(f.type_ids || []).length) {
            errs.push({ id: "del_scope", label: "Loại đề nghị", location: "Phạm vi", message: "Chọn ít nhất một loại đề nghị cụ thể." });
        }
        if (!(f.reason || "").trim()) {
            errs.push({ id: "del_reason", label: "Lý do ủy quyền", location: "Thông tin ủy quyền", message: "Bắt buộc nhập lý do ủy quyền." });
        }
        if (errs.length) {
            this.state.fieldErrors = errs;
            return;
        }

        this.state.saving = true;
        try {
            await this.orm.call("tp.request.delegation", "tp_save_delegation", [
                {
                    delegate_id: Number(f.delegate_id),
                    scope_mode: f.scope_mode,
                    category_keys: f.category_keys,
                    type_ids: f.type_ids,
                    department_ids: f.department_ids,
                    date_from: f.date_from,
                    date_to: f.date_to,
                    reason: f.reason,
                },
            ]);
            this.state.showCreate = false;
            this.notification.add("Đã tạo ủy quyền phê duyệt thành công.", { type: "success" });
            await this.load();
            this.env.bus.trigger("TP_REQUEST:REFRESH_COUNTS");
        } catch (err) {
            this.state.serverError = saveError(err, { verb: "tạo ủy quyền duyệt" });
        } finally {
            this.state.saving = false;
        }
    }

    async confirmRevoke() {
        const tgt = this.state.revokeTarget;
        if (!tgt || this.state.saving) return;
        if (!(this.state.revokeReason || "").trim()) {
            this.state.revokeError = "Bắt buộc nhập lý do thu hồi ủy quyền.";
            return;
        }
        this.state.saving = true;
        this.state.revokeError = "";
        try {
            await this.orm.call("tp.request.delegation", "tp_revoke_delegation", [
                tgt.id,
                this.state.revokeReason,
            ]);
            this.state.revokeTarget = null;
            this.state.revokeReason = "";
            this.notification.add("Đã thu hồi ủy quyền duyệt.", { type: "info" });
            await this.load();
            this.env.bus.trigger("TP_REQUEST:REFRESH_COUNTS");
        } catch (err) {
            this.state.revokeError = extractErrorMessage(err, "Không thể thu hồi ủy quyền.");
        } finally {
            this.state.saving = false;
        }
    }

    openRequest(reqId) {
        if (reqId) {
            openRequestDetail(this.action, reqId, "to_approve");
        }
    }
}

registry.category("actions").add("tp_request.delegations", TpRequestDelegations);
