/** @odoo-module */
import { signal } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { MessagingMenu as MailMessagingMenuModel } from "@mail/core/public_web/messaging_menu/messaging_menu_model";
import { MessagingMenu as MailMessagingMenuComponent } from "@mail/core/public_web/messaging_menu/messaging_menu";

const PRESET_STORAGE_KEY = "tp_do_ann_preset_v1";

export const tpAnnouncementBellState = signal({
    loaded: false,
    loading: false,
    unreadCount: 0,
    needAckCount: 0,
    items: [],
});

let _bellServiceRef = null;

const tpAnnouncementBellService = {
    dependencies: ["orm", "bus_service", "action", "notification"],
    start(env, { orm, bus_service, action, notification }) {
        let inflight = null;

        const refresh = async () => {
            if (inflight) return inflight;
            const prev = tpAnnouncementBellState();
            tpAnnouncementBellState.set({ ...prev, loading: !prev.loaded });
            inflight = (async () => {
                try {
                    const data = await orm.call("tp.announcement", "tp_announcement_bell_data", [8]);
                    const next = {
                        loaded: true,
                        loading: false,
                        unreadCount: Number(data?.unread_count || 0),
                        needAckCount: Number(data?.need_ack_count || 0),
                        items: Array.isArray(data?.items) ? data.items : [],
                    };
                    tpAnnouncementBellState.set(next);
                    return next;
                } catch {
                    tpAnnouncementBellState.set({ ...tpAnnouncementBellState(), loading: false });
                    return tpAnnouncementBellState();
                } finally {
                    inflight = null;
                }
            })();
            return inflight;
        };

        const openAllAnnouncements = async (preset = null) => {
            try {
                if (preset) {
                    browser.sessionStorage.setItem(PRESET_STORAGE_KEY, JSON.stringify(preset));
                } else {
                    browser.sessionStorage.setItem(PRESET_STORAGE_KEY, JSON.stringify({ subtab: "my", read_state: "all" }));
                }
            } catch {
                // ignore storage failure
            }
            await action.doAction("tp_digital_office.action_announcements", {
                clearBreadcrumbs: true,
                additionalContext: preset ? { tp_preset_filter: preset } : {},
            });
        };

        const openAnnouncement = async (announcementId) => {
            const id = Number(announcementId || 0);
            if (!id) {
                return openAllAnnouncements();
            }
            try {
                browser.sessionStorage.setItem(PRESET_STORAGE_KEY, JSON.stringify({ subtab: "my", open_id: id }));
            } catch {
                // ignore
            }
            await action.doAction("tp_digital_office.action_announcements", {
                clearBreadcrumbs: true,
                additionalContext: { tp_announcement_id: id },
            });
        };

        const onBusEvent = async (ev) => {
            const payload = ev?.detail || ev;
            if (!payload || !payload.type) return;
            const latest = await refresh();
            if (payload.type === "announcement_published" || payload.type === "announcement_revised") {
                const match = (latest?.items || []).find((i) => i.id === payload.announcement_id && i.is_unread);
                if (match) {
                    notification.add(
                        `${payload.type === "announcement_revised" ? "Cập nhật thông báo" : "Thông báo mới"}: ${match.name}`,
                        {
                            type: match.priority === "important" ? "warning" : "info",
                            buttons: [
                                {
                                    name: "Xem ngay",
                                    primary: true,
                                    onClick: () => openAnnouncement(match.id),
                                },
                            ],
                        },
                    );
                }
            }
        };

        if (bus_service && typeof bus_service.subscribe === "function") {
            bus_service.subscribe("tp_digital_office/announcement_updated", onBusEvent);
        }

        const api = {
            state: tpAnnouncementBellState,
            refresh,
            openAllAnnouncements,
            openAnnouncement,
        };
        _bellServiceRef = api;

        // Prime initial unread counter cleanly after boot
        browser.setTimeout(() => refresh(), 120);
        return api;
    },
};

registry.category("services").add("tp_announcement_bell", tpAnnouncementBellService);

patch(MailMessagingMenuModel.prototype, {
    _computeGlobalCounter() {
        const baseCount = super._computeGlobalCounter(...arguments);
        const annUnread = Number(tpAnnouncementBellState()?.unreadCount || 0);
        return baseCount + annUnread;
    },
});

patch(MailMessagingMenuComponent.prototype, {
    setup() {
        super.setup(...arguments);
        _bellServiceRef?.refresh();
    },

    get showTpAnnouncementsSection() {
        if (this.env?.inDiscussApp) return false;
        const term = (this.state?.().searchTerm || "").trim().toLowerCase();
        if (term) {
            return this.tpAnnouncementItems.length > 0;
        }
        return true;
    },

    get tpAnnouncementState() {
        return tpAnnouncementBellState();
    },

    get tpAnnouncementItems() {
        const items = tpAnnouncementBellState()?.items || [];
        const term = (this.state?.().searchTerm || "").trim().toLowerCase();
        if (!term) return items;
        return items.filter(
            (it) =>
                (it.name || "").toLowerCase().includes(term) ||
                (it.issuer_name || "").toLowerCase().includes(term) ||
                (it.code || "").toLowerCase().includes(term)
        );
    },

    get isEmpty() {
        if (!this.env?.inDiscussApp && this.tpAnnouncementItems.length > 0) {
            return false;
        }
        return super.isEmpty;
    },

    onClickTpAnnouncement(item) {
        this.close?.();
        _bellServiceRef?.openAnnouncement(item.id);
    },

    onClickTpViewAllAnnouncements() {
        this.close?.();
        _bellServiceRef?.openAllAnnouncements({ subtab: "my", read_state: "all" });
    },
});
