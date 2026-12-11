import { withRpcTimeout } from "../shared/rpc_timeout";
import { useScope, Component, onWillStart, onWillDestroy, proxy, signal, useProps } from "@odoo/owl";
import { useAskRecurrenceUpdatePolicy } from "@calendar/views/ask_recurrence_update_policy_hook";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { uuid } from "@web/core/utils/strings";
import { TpDateTime24Field } from "@tp_web_home/inputs/time24";
import { InlineErrors } from "@tp_web_home/validation/inline_errors";
import { saveError } from "@tp_web_home/validation/validation";
import { isFeatureReleased } from "@tp_branding/release_guard";
import { TpColleaguePicker } from "../shared/colleague_picker";
import { TpMeetingParticipantPicker } from "../shared/meeting_participant_picker";
import { TpShareToDiscussDialog } from "../shared/share_to_discuss_dialog";

function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            const raw = String(reader.result || "");
            const idx = raw.indexOf(",");
            resolve(idx >= 0 ? raw.slice(idx + 1) : raw);
        };
        reader.onerror = () => reject(new Error("Không đọc được tệp tài liệu."));
        reader.readAsDataURL(file);
    });
}

function buildDefaultTimes(initialSlot) {
    const pad = (n) => String(n).padStart(2, "0");
    if (initialSlot?.startIso && initialSlot?.stopIso) {
        return {
            allday: Boolean(initialSlot.allday),
            startIso: initialSlot.startIso,
            stopIso: initialSlot.stopIso,
            startDate: initialSlot.startDate || initialSlot.startIso.slice(0, 10),
            stopDate: initialSlot.stopDate || initialSlot.stopIso.slice(0, 10),
        };
    }
    const now = new Date();
    const dStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
    const startH = Math.min(Math.max(now.getHours() + 1, 8), 16);
    const stopH = Math.min(startH + 1, 18);
    return {
        allday: false,
        startIso: `${dStr}T${pad(startH)}:00`,
        stopIso: `${dStr}T${pad(stopH)}:00`,
        startDate: dStr,
        stopDate: dStr,
    };
}

function formatIsoPreview24h(isoStr) {
    if (!isoStr || isoStr.length < 16) {
        return "";
    }
    const [dPart, tPart] = isoStr.slice(0, 16).split("T");
    const [y, m, d] = dPart.split("-");
    if (!y || !m || !d) {
        return isoStr;
    }
    return `${d}/${m}/${y} · ${tPart || "00:00"}`;
}

/**
 * Unified Create / Edit / Detail modal for Lịch làm việc.
 * - Fullscreen on mobile (< 768px), crisp modal on desktop.
 * - Uses `InlineErrors` + `saveError` (no danger toast on validation/save error).
 * - Never sends invitations before explicit Save; supports recurrence update scopes.
 */
export class TpCalendarEventDialog extends Component {
    static template = "tp_personal_tools.CalendarEventDialog";
    static components = { Dialog, InlineErrors, TpColleaguePicker, TpDateTime24Field, TpMeetingParticipantPicker };
    props = useProps();
    operationToken = uuid();
    roomCreateToken = uuid();
    evFileInputRef = signal.ref();

    setup() {
        this.tpScope = useScope();
        this.orm = withRpcTimeout(useService("orm"));
        this.ui = useService("ui");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.actionService = useService("action");
        this.askRecurrenceUpdatePolicy = useAskRecurrenceUpdatePolicy();
        this.taskSearchTimer = null;
        this.conflictSeq = 0;
        this.taskSearchSeq = 0;

        const slot = buildDefaultTimes(this.props.initialSlot);
        const untilDt = new Date(Date.now() + 86400000 * 14);
        const pad = (n) => String(n).padStart(2, "0");
        const tomorrow = `${untilDt.getFullYear()}-${pad(untilDt.getMonth() + 1)}-${pad(untilDt.getDate())}`;

        this.state = proxy({
            loading: true,
            loadError: null,
            readOnlyMode: false,
            maskedPrivate: false,
            hasConflict: false,
            eventId: Number(this.props.eventId || 0),
            writeDate: "",
            detailCard: null,

            // Form fields
            name: this.props.initialSlot?.title || "",
            eventKind: this.props.initialSlot?.eventKind || "personal",
            projectId: 0,
            linkedTaskId: 0,
            linkedTaskName: "",
            linkableTasks: [],
            taskSearchQuery: "",
            showTaskPicker: false,
            roomId: 0,
            calendarId: 0,
            allday: slot.allday,
            startIso: slot.startIso,
            stopIso: slot.stopIso,
            startDate: slot.startDate,
            stopDate: slot.stopDate,
            invitedColleagues: [],
            participantSelection: null,
            participantSummary: null,
            participantDigest: "",
            location: "",
            useDiscussVideocall: false,
            videocallLocation: "",
            notes: "",
            privacy: "public",
            showAs: "busy",
            alarmIds: [],
            categIds: [],
            recurrency: false,
            rruleTypeUi: "weekly",
            interval: 1,
            endType: "count",
            count: 5,
            until: tomorrow,
            recurrenceUpdate: "self_only",
            wasRecurring: false,
            attachments: [],
            uploadingDoc: false,

            // Reference data
            writableCalendars: [],
            alarms: [],
            tags: [],
            rooms: [],
            projects: [],
            canManageRooms: false,
            showAddRoomBox: false,
            newRoomCode: "",
            newRoomName: "",
            newRoomCapacity: 12,
            newRoomLocation: "",
            newRoomEquipment: "",
            creatingRoom: false,
            selfPartnerId: 0,
            conflicts: [],

            // Status
            dirty: false,
            busy: false,
            rsvpBusy: false,
            attempt: 0,
            serverError: null,
        });

        onWillStart(async () => {
            this.tpIdentity = this.env.services?.tp_identity || null;
            await this.bootstrapDialog();
        });

        onWillDestroy(() => {
            this.conflictSeq++;
            this.taskSearchSeq++;
            if (this.taskSearchTimer) {
                clearTimeout(this.taskSearchTimer);
            }
        });
    }

    async bootstrapDialog() {
        if (this.tpScope.isDestroyed()) { return; }
        this.state.loading = true;
        this.state.loadError = null;
        this.state.hasConflict = false;
        try {
            const [boot, tasks] = await Promise.all([
                this.orm.call("calendar.event", "tp_get_calendar_bootstrap", []),
                this.orm.call("project.task", "tp_list_linkable_tasks", ["", 30]).catch(() => []),
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.state.linkableTasks = Array.isArray(tasks) ? tasks : [];
            this.state.selfPartnerId = boot?.self_partner_id || 0;
            this.state.writableCalendars = (boot?.my_calendars || []).concat(
                (boot?.shared_calendars || []).filter((c) => c.can_write)
            );
            this.state.alarms = boot?.alarms || [];
            this.state.tags = boot?.tags || [];
            this.state.rooms = boot?.rooms || [];
            this.state.projects = boot?.projects || [];
            this.state.canManageRooms = Boolean(boot?.can_manage_rooms);
            if (boot?.primary_calendar_id) {
                this.state.calendarId = boot.primary_calendar_id;
            } else if (this.state.writableCalendars.length) {
                this.state.calendarId = this.state.writableCalendars[0].id;
            }

            if (this.state.eventId > 0) {
                const card = await this.orm.call("calendar.event", "tp_get_event_detail_card", [
                    this.state.eventId,
                ]);
                if (this.tpScope.isDestroyed()) { return; }
                this.applyDetailCard(card);
            }
            await this.refreshConflicts();
            if (this.tpScope.isDestroyed()) { return; }
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.loadError = saveError(err, {
                verb: "mở chi tiết lịch làm việc",
                write: false,
            });
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.loading = false;
        }
    }

    applyDetailCard(card) {
        this.state.detailCard = card;
        this.state.writeDate = card.write_date || "";
        this.state.hasConflict = false;
        this.state.maskedPrivate = Boolean(card.is_masked_private);
        this.state.readOnlyMode = Boolean(card.is_masked_private || !card.user_can_edit);
        this.state.name = card.name || "";
        this.state.eventKind = card.event_kind || "personal";
        this.state.projectId = card.project?.id || 0;
        this.state.linkedTaskId = card.linked_task?.id || 0;
        this.state.linkedTaskName = card.linked_task?.name || "";
        this.state.roomId =
            card.room && card.room_booking_state === "confirmed" ? card.room.id : 0;
        this.state.attachments = card.attachments || [];
        this.state.allday = Boolean(card.allday);
        this.state.startIso = card.start_iso || this.state.startIso;
        this.state.stopIso = card.stop_iso || this.state.stopIso;
        this.state.startDate = card.start_date || this.state.startDate;
        this.state.stopDate = card.stop_date || this.state.stopDate;
        if (card.calendar_id) {
            this.state.calendarId = card.calendar_id;
        }
        this.state.location = card.location || "";
        this.state.videocallLocation = card.videocall_location || "";
        this.state.useDiscussVideocall = this.isDiscussReleased && card.videocall_source === "discuss";
        this.state.notes = card.notes_text || "";
        this.state.privacy = card.privacy || "public";
        this.state.showAs = card.show_as || "busy";
        this.state.alarmIds = [...(card.alarm_ids || [])];
        this.state.categIds = (card.categ_ids || []).map((c) => c.id);
        this.state.recurrency = Boolean(card.recurrency);
        this.state.wasRecurring = Boolean(card.recurrency);
        this.state.rruleTypeUi = card.rrule_type_ui || "weekly";
        this.state.interval = Number(card.interval || 1);
        this.state.endType = card.end_type || "count";
        this.state.count = Number(card.count || 5);
        if (card.until) {
            this.state.until = card.until;
        }
        this.state.invitedColleagues = (card.attendees || [])
            .filter((a) => a.partner_id && a.partner_id !== this.state.selfPartnerId)
            .map((a) => ({
                user_id: a.user_id || 0,
                partner_id: a.partner_id,
                name: a.name,
                avatar_url: a.avatar_url,
                state: a.state,
                state_label: a.state_label,
            }));
        this.state.participantSelection = card.participant_selection || null;
        this.state.participantSummary = card.participant_summary || null;
        this.state.participantDigest = card.participant_summary?.digest || "";
        this.state.dirty = false;
    }

    avatarUrl(url) {
        return this.tpIdentity && url ? this.tpIdentity.versionedUrl(url) : (url || "");
    }

    get dialogTitle() {
        if (this.state.maskedPrivate) {
            return "Khung giờ bận";
        }
        if (this.state.readOnlyMode) {
            return "Chi tiết lịch làm việc";
        }
        return this.state.eventId ? "Chỉnh sửa lịch làm việc" : "Tạo lịch làm việc";
    }

    get dialogSize() {
        return this.ui.isSmall ? "fullscreen" : "lg";
    }

    get timeSummary24h() {
        if (this.state.allday) {
            if (!this.state.startDate) {
                return "";
            }
            const fmt = (d) => d.split("-").reverse().join("/");
            return this.state.startDate === this.state.stopDate
                ? `${fmt(this.state.startDate)} · Cả ngày`
                : `${fmt(this.state.startDate)} – ${fmt(this.state.stopDate)} · Cả ngày`;
        }
        const s = formatIsoPreview24h(this.state.startIso);
        const e = formatIsoPreview24h(this.state.stopIso);
        return s && e ? `${s} → ${e} (24h)` : "";
    }

    get fieldErrors() {
        if (!this.state.attempt) {
            return [];
        }
        const errs = [];
        if (!this.state.name.trim()) {
            errs.push({
                id: "tp_cal_ev_name",
                label: "Tiêu đề sự kiện",
                message: "Vui lòng nhập tiêu đề lịch làm việc.",
            });
        }
        if (this.state.allday) {
            if (!this.state.startDate || !this.state.stopDate) {
                errs.push({
                    id: "tp_cal_ev_start_date",
                    label: "Ngày diễn ra",
                    message: "Vui lòng chọn ngày bắt đầu và ngày kết thúc.",
                });
            } else if (this.state.stopDate < this.state.startDate) {
                errs.push({
                    id: "tp_cal_ev_stop_date",
                    label: "Ngày kết thúc",
                    message: "Ngày kết thúc không được trước ngày bắt đầu.",
                });
            }
        } else {
            if (!this.state.startIso || !this.state.stopIso) {
                errs.push({
                    id: "tp_cal_ev_start_iso",
                    label: "Thời gian",
                    message: "Vui lòng chọn thời gian bắt đầu và kết thúc.",
                });
            } else if (this.state.stopIso <= this.state.startIso) {
                errs.push({
                    id: "tp_cal_ev_stop_iso",
                    label: "Giờ kết thúc",
                    message: "Giờ kết thúc phải sau giờ bắt đầu.",
                });
            }
        }
        if (
            this.state.recurrency &&
            this.state.endType === "end_date" &&
            !this.state.until
        ) {
            errs.push({
                id: "tp_cal_ev_until",
                label: "Ngày kết thúc lặp",
                message: "Vui lòng chọn ngày kết thúc cho chuỗi lịch lặp.",
            });
        }
        return errs;
    }

    hasFieldError(id) {
        return this.fieldErrors.some((e) => e.id === id);
    }

    fieldErrorMessage(id) {
        return this.fieldErrors.find((e) => e.id === id)?.message || "";
    }

    get primaryButtonLabel() {
        if (this.state.busy) {
            return "Đang lưu…";
        }
        const hasInvitees = this.state.invitedColleagues.length > 0;
        if (this.state.eventId) {
            return hasInvitees ? "Lưu và cập nhật lời mời" : "Lưu thay đổi";
        }
        return hasInvitees ? "Tạo lịch và gửi lời mời" : "Lưu lịch";
    }

    markDirty() {
        this.state.dirty = true;
    }

    async refreshConflicts() {
        if (this.tpScope.isDestroyed()) { return; }
        const seq = ++this.conflictSeq;
        if (this.state.readOnlyMode) {
            return;
        }
        try {
            const pids = this.state.invitedColleagues.map((c) => c.partner_id);
            const startVal = this.state.allday ? this.state.startDate : this.state.startIso;
            const stopVal = this.state.allday ? this.state.stopDate : this.state.stopIso;
            const [rows, roomRows] = await Promise.all([
                this.orm.call("calendar.event", "tp_check_schedule_conflicts", [
                    startVal,
                    stopVal,
                    this.state.allday,
                    pids,
                    this.state.eventId || 0,
                ]),
                this.orm.call("tp.meeting.room", "tp_list_available_rooms", [
                    startVal,
                    stopVal,
                    this.state.allday,
                    this.state.eventId || 0,
                ]),
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            if (seq !== this.conflictSeq) { return; }
            this.state.conflicts = Array.isArray(rows) ? rows : [];
            if (Array.isArray(roomRows)) {
                this.state.rooms = roomRows;
            }
        } catch (err) {
            if (this.tpScope.isDestroyed() || seq !== this.conflictSeq) { return; }
            this.state.serverError = saveError(err, { verb: "kiểm tra lịch trùng", write: false });
        }
    }

    get selectedRoomConflict() {
        const rid = Number(this.state.roomId || 0);
        if (!rid) {
            return "";
        }
        const rm = this.state.rooms.find((r) => r.id === rid);
        return rm && !rm.is_available ? rm.conflict_summary : "";
    }

    onRoomSelectChange() {
        this.markDirty();
        const rid = Number(this.state.roomId || 0);
        if (rid && !this.state.location.trim()) {
            const rm = this.state.rooms.find((r) => r.id === rid);
            if (rm) {
                this.state.location = rm.location ? `${rm.name} (${rm.location})` : rm.name;
            }
        }
        if (rid && this.state.eventKind === "personal") {
            this.state.eventKind = "meeting";
        }
    }

    async onCreateRoomQuick() {
        if (this.tpScope.isDestroyed()) { return; }
        const code = this.state.newRoomCode.trim();
        const name = this.state.newRoomName.trim();
        if (!code || !name || this.state.creatingRoom) {
            return;
        }
        this.state.creatingRoom = true;
        this.state.serverError = null;
        try {
            const room = await this.orm.call("tp.meeting.room", "tp_save_meeting_room", [
                0,
                {
                    code,
                    name,
                    capacity: Number(this.state.newRoomCapacity || 10),
                    location: this.state.newRoomLocation,
                    equipment_note: this.state.newRoomEquipment,
                },
                this.roomCreateToken,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.roomCreateToken = uuid();
            await this.refreshConflicts();
            if (this.tpScope.isDestroyed()) { return; }
            this.state.roomId = room.id;
            this.onRoomSelectChange();
            this.state.showAddRoomBox = false;
            this.state.newRoomCode = "";
            this.state.newRoomName = "";
            this.state.newRoomLocation = "";
            this.state.newRoomEquipment = "";
            this.notification.add(`Đã thêm phòng họp "${room.name}".`, { type: "success" });
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.serverError = saveError(err, { verb: "thêm phòng họp" });
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.creatingRoom = false;
        }
    }

    async onEventDocSelected(ev) {
        if (this.tpScope.isDestroyed()) { return; }
        const files = Array.from(ev.target.files || []);
        if (!files.length || !this.state.eventId || this.state.uploadingDoc) {
            return;
        }
        this.state.uploadingDoc = true;
        this.state.serverError = null;
        try {
            for (const f of files) {
                const b64 = await readFileAsBase64(f);
                if (this.tpScope.isDestroyed()) { return; }
                const att = await this.orm.call(
                    "calendar.event",
                    "tp_upload_event_attachment",
                    [Number(this.state.eventId), f.name, b64, f.type || ""]
                );
                if (this.tpScope.isDestroyed()) { return; }
                this.state.attachments = [att, ...this.state.attachments];
            }
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.serverError = saveError(err, { verb: "đính kèm tài liệu họp" });
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.uploadingDoc = false;
            if (this.evFileInputRef()) {
                this.evFileInputRef().value = "";
            }
        }
    }

    async onDeleteEventDoc(att) {
        if (this.tpScope.isDestroyed()) { return; }
        if (!this.state.eventId) {
            return;
        }
        try {
            await this.orm.call("calendar.event", "tp_delete_event_attachment", [
                Number(this.state.eventId),
                Number(att.id),
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.state.attachments = this.state.attachments.filter((a) => a.id !== att.id);
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.serverError = saveError(err, { verb: "xóa tài liệu đính kèm" });
        }
    }

    onStartIsoChange(val) {
        this.state.startIso = val || "";
        this.onTimeFieldChange();
    }

    onStopIsoChange(val) {
        this.state.stopIso = val || "";
        this.onTimeFieldChange();
    }

    onTimeFieldChange() {
        this.markDirty();
        if (!this.state.allday && this.state.startIso && this.state.stopIso <= this.state.startIso) {
            const dt = new Date(this.state.startIso);
            if (!Number.isNaN(dt.getTime())) {
                const pad = (n) => String(n).padStart(2, "0");
                const plus1h = new Date(dt.getTime() + 3600000);
                this.state.stopIso = `${plus1h.getFullYear()}-${pad(plus1h.getMonth() + 1)}-${pad(
                    plus1h.getDate()
                )}T${pad(plus1h.getHours())}:${pad(plus1h.getMinutes())}`;
            }
        }
        if (this.state.allday && this.state.startDate && this.state.stopDate < this.state.startDate) {
            this.state.stopDate = this.state.startDate;
        }
        this.refreshConflicts();
    }

    onColleaguesChange(list) {
        this.state.invitedColleagues = list;
        this.markDirty();
        this.refreshConflicts();
    }

    onParticipantSelectionChange({ selection, summary, digest }) {
        this.state.participantSelection = selection;
        this.state.participantSummary = summary;
        this.state.participantDigest = digest || "";
        this.markDirty();
        this.refreshConflicts();
    }

    toggleAlarm(alarmId) {
        this.markDirty();
        if (this.state.alarmIds.includes(alarmId)) {
            this.state.alarmIds = this.state.alarmIds.filter((id) => id !== alarmId);
        } else {
            this.state.alarmIds = [...this.state.alarmIds, alarmId];
        }
    }

    onTaskSearchInput(ev) {
        const seq = ++this.taskSearchSeq;
        const q = ev.target.value || "";
        this.state.taskSearchQuery = q;
        if (this.taskSearchTimer) {
            clearTimeout(this.taskSearchTimer);
        }
        this.taskSearchTimer = setTimeout(async () => {
            if (this.tpScope.isDestroyed()) { return; }
            try {
                const list = await this.orm.call("project.task", "tp_list_linkable_tasks", [q, 30]);
                if (this.tpScope.isDestroyed()) { return; }
                if (seq !== this.taskSearchSeq) { return; }
                this.state.linkableTasks = Array.isArray(list) ? list : [];
            } catch {
                if (this.tpScope.isDestroyed()) { return; }
                // ignore transient search failure
            }
        }, 220);
    }

    selectLinkedTask(t) {
        this.state.linkedTaskId = t.id;
        this.state.linkedTaskName = t.name;
        this.state.showTaskPicker = false;
        if (!this.state.eventId && this.state.eventKind === "personal") {
            this.state.eventKind = "task_block";
        }
        this.markDirty();
    }

    clearLinkedTask() {
        this.state.linkedTaskId = 0;
        this.state.linkedTaskName = "";
        this.markDirty();
    }

    async openLinkedTask(ev, taskId) {
        if (this.tpScope.isDestroyed()) { return; }
        const tid = Number(taskId || 0);
        if (!tid || ev?.ctrlKey || ev?.metaKey || ev?.button === 1) {
            return;
        }
        ev?.preventDefault?.();
        this.props.close();
        await this.actionService.doAction("tp_personal_tools.action_personal_todo", {
            clearBreadcrumbs: true,
            additionalContext: { active_id: tid, default_task_id: tid },
            props: { resId: tid },
        });
        if (this.tpScope.isDestroyed()) { return; }
    }

    async onSave() {
        if (this.tpScope.isDestroyed()) { return; }
        if (this.state.busy || this.state.readOnlyMode) {
            return;
        }
        this.state.serverError = null;
        this.state.hasConflict = false;
        this.state.attempt++;
        if (this.fieldErrors.length) {
            return;
        }
        this.state.busy = true;
        try {
            const payload = {
                name: this.state.name.trim(),
                event_kind: this.state.eventKind || "personal",
                project_id: Number(this.state.projectId) || 0,
                linked_task_id: Number(this.state.linkedTaskId) || 0,
                expected_write_date: this.state.writeDate || "",
                room_id: Number(this.state.roomId) || 0,
                room_booking_state: Number(this.state.roomId) ? "confirmed" : "none",
                calendar_id: Number(this.state.calendarId) || false,
                allday: this.state.allday,
                start_iso: this.state.startIso,
                stop_iso: this.state.stopIso,
                start_date: this.state.startDate,
                stop_date: this.state.stopDate,
                partner_ids: this.state.invitedColleagues.map((c) => c.partner_id),
                participant_selection: Number(this.state.roomId) > 0 ? this.state.participantSelection : null,
                participant_digest: Number(this.state.roomId) > 0 ? this.state.participantDigest : "",
                in_app_meeting: Number(this.state.roomId) > 0,
                location: this.state.location,
                use_discuss_videocall: this.isDiscussReleased && this.state.useDiscussVideocall,
                videocall_location: this.state.videocallLocation,
                notes: this.state.notes,
                privacy: this.state.privacy,
                show_as: this.state.showAs,
                alarm_ids: this.state.alarmIds,
                categ_ids: this.state.categIds,
                recurrency: this.state.recurrency,
                rrule_type_ui: this.state.rruleTypeUi,
                interval: Number(this.state.interval || 1),
                end_type: this.state.endType,
                count: Number(this.state.count || 5),
                until: this.state.until,
                recurrence_update: this.state.recurrenceUpdate,
            };
            const savedCard = await this.orm.call("calendar.event", "tp_save_calendar_event", [
                this.state.eventId || 0,
                payload,
                this.operationToken,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            const msg = this.state.eventId
                ? "Đã cập nhật lịch làm việc."
                : this.state.invitedColleagues.length
                  ? "Đã tạo lịch và gửi lời mời cho người tham gia."
                  : "Đã lưu lịch làm việc.";
            this.notification.add(msg, { type: "success" });
            this.state.dirty = false;
            await this.props.onSaved?.(savedCard);
            if (this.tpScope.isDestroyed()) { return; }
            this.props.close();
        } catch (err) {
            if (this.tpScope.isDestroyed()) { return; }
            const parsed = saveError(err, { verb: "lưu lịch làm việc" });
            this.state.serverError = parsed;
            const rawMsg = String(parsed?.message || parsed?.summary || "");
            this.state.hasConflict =
                rawMsg.includes("cập nhật ở nơi khác") || rawMsg.includes("cập nhật bởi phiên khác");
        } finally {
            if (this.tpScope.isDestroyed()) { return; }
            this.state.busy = false;
        }
    }

    async onRespondRsvp(statusKey) {
        if (this.tpScope.isDestroyed()) { return; }
        if (!this.state.eventId || this.state.rsvpBusy) {
            return;
        }
        this.state.rsvpBusy = true;
        this.state.serverError = null;
        try {
            await this.orm.call("calendar.event", "change_attendee_status", [
                [this.state.eventId],
                statusKey,
                this.state.wasRecurring ? "self_only" : false,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.notification.add("Đã cập nhật phản hồi lời mời.", { type: "success" });
            const refreshed = await this.orm.call("calendar.event", "tp_get_event_detail_card", [
                this.state.eventId,
            ]);
            if (this.tpScope.isDestroyed()) { return; }
            this.applyDetailCard(refreshed);
            await this.props.onSaved?.(refreshed);
            if (this.tpScope.isDestroyed()) { return; }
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

    onOpenShare() {
        if (!this.state.eventId || this.state.maskedPrivate || !this.isDiscussReleased) {
            return;
        }
        this.dialog.add(TpShareToDiscussDialog, {
            targetModel: "calendar.event",
            targetId: this.state.eventId,
            targetTitle: this.state.name,
        });
    }

    async onRequestDelete() {
        if (this.tpScope.isDestroyed()) { return; }
        if (!this.state.eventId || this.state.readOnlyMode) {
            return;
        }
        let recurrenceScope = "self_only";
        if (this.state.wasRecurring) {
            recurrenceScope = await this.askRecurrenceUpdatePolicy();
            if (this.tpScope.isDestroyed()) { return; }
            if (!recurrenceScope) {
                return;
            }
        }
        this.dialog.add(ConfirmationDialog, {
            title: "Xóa lịch làm việc",
            body: `Bạn có chắc chắn muốn xóa sự kiện "${this.state.name}" không?`,
            confirmLabel: "Xóa sự kiện",
            confirmClass: "btn-danger",
            cancelLabel: "Giữ lại",
            confirm: async () => {
                if (this.tpScope.isDestroyed()) { return; }
                this.state.busy = true;
                try {
                    await this.orm.call("calendar.event", "tp_delete_calendar_event", [
                        this.state.eventId,
                        recurrenceScope,
                    ]);
                    if (this.tpScope.isDestroyed()) { return; }
                    this.notification.add("Đã xóa sự kiện khỏi lịch.", { type: "success" });
                    await this.props.onDeleted?.(this.state.eventId);
                    if (this.tpScope.isDestroyed()) { return; }
                    this.props.close();
                } catch (err) {
                    if (this.tpScope.isDestroyed()) { return; }
                    this.state.serverError = saveError(err, { verb: "xóa sự kiện" });
                } finally {
            if (this.tpScope.isDestroyed()) { return; }
                    this.state.busy = false;
                }
            },
            cancel: () => {},
        });
    }

    onRequestClose() {
        if (this.state.dirty && !this.state.busy && !this.state.readOnlyMode) {
            this.dialog.add(ConfirmationDialog, {
                title: "Bỏ thay đổi chưa lưu?",
                body: "Bạn đang có thông tin lịch làm việc chưa lưu. Đóng cửa sổ sẽ hủy các thay đổi này.",
                confirmLabel: "Bỏ thay đổi",
                confirmClass: "btn-danger",
                cancelLabel: "Tiếp tục chỉnh sửa",
                confirm: () => this.props.close(),
                cancel: () => {},
            });
            return;
        }
        this.props.close();
    }
}
