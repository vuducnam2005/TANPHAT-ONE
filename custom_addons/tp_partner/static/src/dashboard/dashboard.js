import { Component, onWillDestroy, onWillStart, proxy } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { ptPrefs } from "../prefs";
import { TpPartnerPrefs } from "../sidebar/sidebar";

/** Display order and look of the six KPI cards (numbers and rights come from the server). */
export const CARD_META = {
    active: { label: "Đối tác đang hợp tác", icon: "handshake", tone: "blue" },
    customer: { label: "Khách hàng / Chủ đầu tư", icon: "business", tone: "teal" },
    subcontractor: { label: "Nhà thầu phụ", icon: "factory", tone: "amber" },
    supplier: { label: "Nhà cung cấp & Tư vấn", icon: "inventory_2", tone: "purple" },
    documents: { label: "Hồ sơ năng lực sắp hết hạn", icon: "description", tone: "orange" },
    activities: { label: "Việc cần làm quá hạn", icon: "event_busy", tone: "red" },
};
const PERIOD_LABELS = { month: "tháng này", quarter: "quý này", year: "năm nay", custom: "kỳ đã chọn" };

function filterKey() {
    return `tp_partner_dash:v1:${session.db || ""}:${user.userId || 0}`;
}
/** Saved filters (per database and user): only option values, never record data. */
export function loadFilters() {
    try {
        const raw = JSON.parse(browser.localStorage.getItem(filterKey()) || "null") || {};
        return {
            period: ["month", "quarter", "year", "custom"].includes(raw.period) ? raw.period : "month",
            date_from: typeof raw.date_from === "string" ? raw.date_from : "",
            date_to: typeof raw.date_to === "string" ? raw.date_to : "",
            role_id: Number.isInteger(raw.role_id) ? raw.role_id : false,
            state_id: Number.isInteger(raw.state_id) ? raw.state_id : false,
            owner: raw.owner === "me" ? "me" : "all",
        };
    } catch {
        return { period: "month", date_from: "", date_to: "", role_id: false, state_id: false, owner: "all" };
    }
}
function saveFilters(filters) {
    try {
        browser.localStorage.setItem(filterKey(), JSON.stringify(filters));
    } catch {
        // Private mode: filters stay for this screen only.
    }
}

/** orm.call returns the raw action; derive `views` from `view_mode` as /web/action/load would. */
function withViews(action) {
    if (action?.type !== "ir.actions.act_window" || action.views) {
        return action;
    }
    const modes = (action.view_mode || "list,form").split(",").map((m) => m.trim());
    return { ...action, views: modes.map((m) => [false, m === "tree" ? "list" : m]) };
}

/**
 * CRM-002 "Tổng quan Khách hàng & Đối tác" (/app/doi-tac). Every number comes from
 * res.partner.get_tp_partner_dashboard (read with the user's rights); every click calls the
 * whitelisted res.partner.action_tp_partner_open_kpi, so a card opens exactly what it counts.
 * A response is applied only if it answers the latest request (`seq`), and never after teardown.
 */
export class TpPartnerDashboard extends Component {
    static template = "tp_partner.Dashboard";
    static components = { TpPartnerPrefs };

    cardMeta = CARD_META;
    prefs = ptPrefs;

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.seq = 0;
        this.alive = true;
        this.state = proxy({ loading: true, error: "", data: null, filters: loadFilters(), opening: "" });
        onWillStart(() => this.reload());
        onWillDestroy(() => {
            this.alive = false;
        });
    }

    get skeleton() {
        return Object.keys(CARD_META);
    }
    get periodLabel() {
        return PERIOD_LABELS[this.state.data?.period?.key] || PERIOD_LABELS.month;
    }

    async reload() {
        const seq = ++this.seq;
        this.state.loading = true;
        this.state.error = "";
        try {
            const data = await this.orm.call("res.partner", "get_tp_partner_dashboard", [this.serverFilters()]);
            if (!this.alive || seq !== this.seq) {
                return;
            }
            this.state.data = data;
        } catch (error) {
            if (!this.alive || seq !== this.seq) {
                return;
            }
            this.state.error = error?.data?.message || "Không tải được, thử làm mới.";
        } finally {
            if (this.alive && seq === this.seq) {
                this.state.loading = false;
            }
        }
    }

    serverFilters() {
        const f = this.state.filters;
        return {
            period: f.period,
            date_from: f.period === "custom" ? f.date_from || false : false,
            date_to: f.period === "custom" ? f.date_to || false : false,
            role_id: f.role_id || false,
            state_id: f.state_id || false,
            owner: f.owner,
        };
    }

    setFilter(name, value) {
        this.state.filters[name] = value;
        saveFilters({ ...this.state.filters });
        this.reload();
    }

    cards() {
        return (this.state.data?.cards || []).map((card) => ({ ...card, meta: CARD_META[card.key] }));
    }

    cardTone(card) {
        if (card.key === "documents" && card.access) {
            return card.expired ? "red" : card.value ? "orange" : "muted";
        }
        if (card.key === "activities" && card.access) {
            return card.value ? "red" : "muted";
        }
        return card.meta.tone;
    }

    cardNote(card) {
        if (!card.access) {
            return "Không có quyền";
        }
        switch (card.key) {
            case "active":
                return `+${card.new_in_period || 0} mới trong ${this.periodLabel}`;
            case "subcontractor":
                return card.avg_score ? `Điểm đánh giá TB ${card.avg_score}/5` : "Theo vai trò Nhà thầu phụ";
            case "documents":
                return card.expired ? `${card.expired} hồ sơ đã quá hạn` : "Trong 30 ngày tới";
            case "activities":
                return "Trên hồ sơ đối tác";
            case "customer":
                return "Theo vai trò Khách hàng / CĐT";
            default:
                return "Nhà cung cấp và đơn vị tư vấn";
        }
    }

    async openCard(card) {
        if (!card.access || this.state.opening) {
            return;
        }
        this.state.opening = card.key;
        try {
            const action = await this.orm.call("res.partner", "action_tp_partner_open_kpi", [card.key, this.serverFilters()]);
            if (this.alive) {
                await this.action.doAction(withViews(action));
            }
        } catch (error) {
            if (this.alive) {
                this.state.error = error?.data?.message || "Không mở được danh sách, thử làm mới.";
            }
        } finally {
            if (this.alive) {
                this.state.opening = "";
            }
        }
    }

    createPartner() {
        return this.action.doAction("tp_partner.action_partners", { viewType: "form" });
    }
}

registry.category("actions").add("tp_partner.dashboard", TpPartnerDashboard);
