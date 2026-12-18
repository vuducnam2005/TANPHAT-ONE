import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { AdminDeleteDayDialog, AdminEditDayDialog } from "./admin_edit";
import { PAGE_SIZES, cellNote, formatDate, lateText, pagerText } from "./common";

// ATT-ENTI-NOTES-001: the sync source strip ("Đồng bộ tự động… / Cập nhật… / Dữ liệu đến… / máy chấm công…") was removed
// from every attendance screen at the user's request; sync health stays on the admin pages.

/**
 * Compact realtime attendance status bar shared across Tổng quan, Bảng công and Công của tôi.
 * Shows live states without resetting filters:
 * - Đã nhận lượt chấm lúc HH:MM:SS / Đang xử lý / Đã cập nhật
 * - Mất kết nối bộ nhận / Có sự kiện chờ xử lý
 * - Dữ liệu cũ X giây / X phút (ticked locally every second using server clock offset)
 */
export class AttRealtimeBar extends Component {
    static template = "tp_hr_attendance.RealtimeBar";
    props = useProps();

    setup() {
        this.tick = proxy({ now: Date.now() });
        this._timer = null;
        onMounted(() => {
            this._timer = browser.setInterval(() => {
                this.tick.now = Date.now();
            }, 1000);
        });
        onWillUnmount(() => {
            browser.clearInterval(this._timer);
            this._timer = null;
        });
    }

    get source() {
        return this.props.source || null;
    }

    get gateway() {
        return this.source?.gateway || null;
    }

    get live() {
        return this.props.liveState || {};
    }

    get isGatewayOffline() {
        const src = this.source;
        const gw = this.gateway;
        if (!src) {
            return false;
        }
        if (gw?.primary) {
            return gw.status === "offline" || src.health === "error";
        }
        return src.connected && src.health === "error";
    }

    get isGatewayPaused() {
        return Boolean(this.gateway?.primary && this.gateway.intake_paused);
    }

    get pendingCount() {
        const gw = this.gateway;
        if (!gw) {
            return 0;
        }
        return Number(gw.queue_depth || 0) + Number(gw.pending_map_count || 0);
    }

    get phaseInfo() {
        const live = this.live;
        const gw = this.gateway;
        const clock = live.receivedClock || gw?.last_event_clock || "";
        if (this.isGatewayOffline) {
            return { tone: "danger", icon: "wifi_off", text: "Mất kết nối bộ nhận" };
        }
        if (this.isGatewayPaused) {
            return { tone: "warn", icon: "pause_circle", text: "Đã khóa nhận dữ liệu" };
        }
        if (live.phase === "processing" || this.props.refreshing) {
            return {
                tone: "info",
                icon: "sync",
                text: clock ? `Đã nhận lượt chấm lúc ${clock} · Đang xử lý…` : "Đang xử lý…",
            };
        }
        if (live.phase === "updated" && clock) {
            return { tone: "ok", icon: "check_circle", text: `Đã nhận lượt chấm lúc ${clock} · Đã cập nhật` };
        }
        if (clock) {
            return { tone: "ok", icon: "check_circle", text: `Đã nhận lượt chấm lúc ${clock} · Đã cập nhật` };
        }
        return { tone: "ok", icon: "check_circle", text: "Đã cập nhật" };
    }

    get stalenessText() {
        const src = this.source;
        if (!src) {
            return "";
        }
        const offset = Number(this.live.serverOffsetMs || 0);
        const refTs = Number(this.live.updatedAtMs || src.updated_ts || 0);
        if (!refTs) {
            return "";
        }
        const nowServer = this.tick.now + offset;
        const sec = Math.max(0, Math.floor((nowServer - refTs) / 1000));
        if (sec < 60) {
            return `Dữ liệu cũ ${sec} giây`;
        }
        const mins = Math.floor(sec / 60);
        if (mins < 60) {
            return `Dữ liệu cũ ${mins} phút`;
        }
        const hrs = Math.floor(mins / 60);
        const rem = mins % 60;
        return rem ? `Dữ liệu cũ ${hrs} giờ ${rem} phút` : `Dữ liệu cũ ${hrs} giờ`;
    }
}

export class AttPager extends Component {
    static template = "tp_hr_attendance.Pager";
    props = useProps();
    /** Page sizes offered: ``props.sizes`` when a screen allows fewer (the group dialog: 10/20/50). */
    get sizes() {
        return this.props.sizes || PAGE_SIZES;
    }
    get text() {
        return pagerText(this.props.data, this.props.unit || "dòng");
    }
    onSize(value) {
        return this.props.onSize(Number(value));
    }
}

/** Period rows: one line per person with the machine late total for exactly the viewed period. */
export class PeriodTable extends Component {
    static template = "tp_hr_attendance.PeriodTable";
    props = useProps();
    setup() {
        this.lateText = lateText;
    }
}

/** Header, two late metrics for the exact source period, then only Thứ/ngày · Giờ vào · Giờ ra. */
export class PersonDetail extends Component {
    static template = "tp_hr_attendance.PersonDetail";
    props = useProps();
    setup() {
        this.cellNote = cellNote;
        this.formatDate = formatDate;
    }
    get late() {
        return this.props.data.late;
    }
    /** Day sums from the attendance device carry no note. */
    get lateNote() {
        const late = this.late;
        if (late.state !== "exact") {
            return late.text;
        }
        if (late.note) {
            return late.note;
        }
        return "";
    }
    /** "Sửa" column: Original Admin only (server flag ``can_admin_edit``) and a handler from the dialog. */
    get canEdit() {
        return Boolean(this.props.onEdit && this.props.data.can_admin_edit);
    }
}

export class PersonDialog extends Component {
    static template = "tp_hr_attendance.PersonDialog";
    static components = { Dialog, InlineErrors, PersonDetail };
    props = useProps();
    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = proxy({ data: null, serverError: null, attempt: 0 });
        onWillStart(() => this.load());
    }
    editDay(row) {
        const employee = this.state.data?.employee;
        if (!employee || row.future) {
            return;
        }
        const refresh = () => {
            this.load();
            this.props.onChanged?.();
        };
        this.dialog.add(AdminEditDayDialog, {
            employee,
            workDate: row.date,
            currentIn: row.in || "",
            currentOut: row.out || "",
            onSaved: refresh,
            onDeleted: refresh,
        });
    }
    deleteDay(row) {
        const employee = this.state.data?.employee;
        if (!employee || row.future || !row.can_delete) {
            return;
        }
        this.dialog.add(AdminDeleteDayDialog, {
            employee,
            workDate: row.date,
            onDeleted: () => {
                this.load();
                this.props.onChanged?.();
            },
        });
    }
    async clearDayNote(row) {
        const employee = this.state.data?.employee;
        if (!employee || row.future) {
            return;
        }
        try {
            await this.orm.call("tp.hr.attendance.sheet.override", "tp_admin_clear_day_note", [employee.id, row.date]);
            this.notification.add(`Đã xóa ghi chú ngày ${formatDate(row.date)}.`, { type: "success" });
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "xóa ghi chú ngày" });
            this.state.attempt++;
        }
    }
    async load() {
        try {
            this.state.data = await this.orm.call("tp.hr.attendance.day", "tp_person", [this.props.params]);
            this.state.serverError = null;
        } catch (error) {
            this.state.serverError = saveError(error, { verb: "tải giờ theo ngày" });
            this.state.attempt++;
        }
    }
}
