import { withRpcTimeout } from "../shared/rpc_timeout";
import { useScope, onWillStart, proxy } from "@odoo/owl";
import { useAskRecurrenceUpdatePolicy } from "@calendar/views/ask_recurrence_update_policy_hook";
import { CalendarCommonPopover } from "@web/views/calendar/calendar_common/calendar_common_popover";
import { useService } from "@web/core/utils/hooks";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { isFeatureReleased } from "@tp_branding/release_guard";
import { TpShareToDiscussDialog } from "../shared/share_to_discuss_dialog";

/**
 * Clean, concise quick-view popover when clicking an event on Lịch làm việc.
 * - Strictly masks private events (`'Bận'`, zero organizer/attendee/note leaks).
 * - Allows invited attendees to RSVP (`Chấp nhận`, `Chưa chắc`, `Từ chối`) even when `user_can_edit=false`.
 * - Shows Edit/Delete ONLY when `user_can_edit=true`.
 */
export class TpCalendarPopover extends CalendarCommonPopover {
    static template = "tp_personal_tools.CalendarPopover";
    static components = {
        ...CalendarCommonPopover.components,
        InlineErrors,
    };

    setup() {
        super.setup();
        this.tpScope = useScope();
        this.orm = withRpcTimeout(useService("orm"));
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.actionService = useService("action");
        this.tpIdentity = this.env.services?.tp_identity || null;
        this.askRecurrenceUpdatePolicy = useAskRecurrenceUpdatePolicy();

        this.state = proxy({
            loading: true,
            card: null,
            rsvpBusy: false,
            serverError: null,
        });

        onWillStart(async () => {
            await this.loadCard();
        });
    }

    avatarUrl(url) {
        return this.tpIdentity && url ? this.tpIdentity.versionedUrl(url) : (url || "");
    }

    async loadCard() {
        if (this.tpScope.isDestroyed()) { return; }
        this.state.loading = true;
        try {
            const card = await this.orm.call("calendar.event", "tp_get_event_detail_card", [
                Number(this.props.record.id),
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.state.card = card;
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.serverError = saveError(err, { verb: "tải chi tiết lịch", write: false });
            // Fallback to safe minimal record data if offline/transient error
            const rec = this.props.record;
            const isPriv = rec.rawRecord?.privacy === "private" && !rec.rawRecord?.user_can_edit;
            this.state.card = {
                id: rec.id,
                name: isPriv ? "Bận" : rec.title || "Lịch làm việc",
                is_masked_private: isPriv,
                time_display: [this.date, this.time].filter(Boolean).join(" · "),
                organizer: { name: "" },
                attendees: [],
                location: "",
                videocall_location: "",
                privacy_label: isPriv ? "Riêng tư (chỉ hiện Bận)" : "Lịch làm việc",
                user_can_edit: Boolean(rec.rawRecord?.user_can_edit),
                is_attendee: false,
                my_status: "",
                recurrency: Boolean(rec.rawRecord?.recurrency),
            };
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.loading = false;
        }
    }

    get visibleAttendees() {
        return (this.state.card?.attendees || []).slice(0, 5);
    }

    get hiddenAttendeeCount() {
        const total = this.state.card?.attendees?.length || 0;
        return Math.max(0, total - 5);
    }

    async onRespondStatus(nextStatus) {
        if (this.tpScope.isDestroyed()) { return; }
        const card = this.state.card;
        if (!card || this.state.rsvpBusy || card.my_status === nextStatus) {
            return;
        }
        let recurrenceUpdate = false;
        if (card.recurrency) {
            recurrenceUpdate = await this.askRecurrenceUpdatePolicy();
            if (this.tpScope.isDestroyed()) { return; }
            if (!recurrenceUpdate) {
                return;
            }
        }
        this.state.rsvpBusy = true;
        this.state.serverError = null;
        try {
            await this.orm.call("calendar.event", "change_attendee_status", [
                [card.id],
                nextStatus,
                recurrenceUpdate,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.notification.add("Đã cập nhật phản hồi lời mời.", { type: "success" });
            await this.props.model.load();
            if (this.tpScope.isDestroyed()) { return; }
            this.props.close();
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.serverError = saveError(err, { verb: "cập nhật phản hồi lời mời" });
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.rsvpBusy = false;
        }
    }

    get isDiscussReleased() {
        return isFeatureReleased("personal_tools.discuss");
    }

    async onOpenLinkedTask(ev) {
        if (this.tpScope.isDestroyed()) { return; }
        const lt = this.state.card?.linked_task;
        if (!lt?.id || ev?.ctrlKey || ev?.metaKey || ev?.button === 1) {
            return;
        }
        ev?.preventDefault?.();
        this.props.close();
        await this.actionService.doAction("tp_personal_tools.action_personal_todo", {
            clearBreadcrumbs: true,
            additionalContext: { active_id: lt.id, default_task_id: lt.id },
            props: { resId: lt.id },
        });
        if (this.tpScope.isDestroyed()) { return; }
    }

    onShareToDiscuss() {
        const card = this.state.card;
        if (!card || card.is_masked_private || !this.isDiscussReleased) {
            return;
        }
        this.props.close();
        this.dialog.add(TpShareToDiscussDialog, {
            targetModel: "calendar.event",
            targetId: card.id,
            targetTitle: card.name,
        });
    }
}
