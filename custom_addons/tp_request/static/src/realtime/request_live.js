/** @odoo-module **/
import { proxy } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";

const FALLBACK_POLL_MS = 25000;
const DEBOUNCE_MS = 180;

function clampNonNegative(value) {
    const num = Number(value);
    if (!Number.isFinite(num) || num < 0) {
        return 0;
    }
    return Math.floor(num);
}

export const tpRequestLiveService = {
    dependencies: ["orm", "bus_service"],
    start(env, { orm, bus_service }) {
        const busService = bus_service || env.services?.bus_service || null;
        const state = proxy({
            sidebar: {
                to_approve: 0,
                to_execute: 0,
                mine_pending: 0,
                mine_returned: 0,
                intervene: 0,
                delegated_to_approve: 0,
            },
            attendance: {
                to_approve: 0,
                badge_count: 0,
                mine_pending: 0,
                mine_returned: 0,
                can_see_to_approve: false,
                can_see_processed: false,
                is_system_admin: false,
            },
            loadedSidebar: false,
            loadedAttendance: false,
        });

        let sidebarSeq = 0;
        let attSeq = 0;
        let destroyed = false;
        let debounceTimer = null;
        let pollTimer = null;
        let lastEventPayload = {};
        const listeners = new Set();

        async function refreshSidebar() {
            if (destroyed) return;
            const seq = ++sidebarSeq;
            try {
                const counts = await orm.silent.call("tp.request", "tp_sidebar_counts", []);
                if (destroyed || seq !== sidebarSeq || !counts) {
                    return state.sidebar;
                }
                state.sidebar.to_approve = clampNonNegative(counts.to_approve);
                state.sidebar.to_execute = clampNonNegative(counts.to_execute);
                state.sidebar.mine_pending = clampNonNegative(counts.mine_pending);
                state.sidebar.mine_returned = clampNonNegative(counts.mine_returned);
                state.sidebar.intervene = clampNonNegative(counts.intervene);
                state.sidebar.delegated_to_approve = clampNonNegative(counts.delegated_to_approve);
                state.loadedSidebar = true;
            } catch {
                // Keep last confirmed counts cleanly during transient reconnects.
            }
            return state.sidebar;
        }

        async function refreshAttendance() {
            if (destroyed) return;
            const seq = ++attSeq;
            try {
                const counts = await orm.silent.call("tp.request", "tp_attendance_request_counts", []);
                if (destroyed || seq !== attSeq || !counts) {
                    return state.attendance;
                }
                const toApprove = clampNonNegative(counts.to_approve);
                state.attendance.to_approve = toApprove;
                state.attendance.badge_count = clampNonNegative(
                    counts.badge_count !== undefined ? counts.badge_count : toApprove
                );
                state.attendance.mine_pending = clampNonNegative(counts.mine_pending);
                state.attendance.mine_returned = clampNonNegative(counts.mine_returned);
                state.attendance.can_see_to_approve = Boolean(counts.can_see_to_approve);
                state.attendance.can_see_processed = Boolean(counts.can_see_processed);
                state.attendance.is_system_admin = Boolean(counts.is_system_admin);
                state.loadedAttendance = true;
            } catch {
                // Keep last confirmed counts cleanly during transient reconnects.
            }
            return state.attendance;
        }

        function emitInvalidate(payload = {}) {
            if (destroyed) return;
            const detail = payload && typeof payload === "object" ? payload : {};
            for (const cb of [...listeners]) {
                try {
                    cb(detail);
                } catch {
                    // Isolate subscriber errors so one view never blocks others.
                }
            }
            try {
                env.bus.trigger("TP_REQUEST:LIVE_UPDATED", detail);
            } catch {
                // Ignore if bus already torn down.
            }
        }

        async function refreshAll(payload = {}, { notify = true } = {}) {
            const tasks = [refreshSidebar(), refreshAttendance()];
            await Promise.allSettled(tasks);
            if (notify) {
                emitInvalidate(payload);
            }
        }

        function scheduleInvalidate(payload = {}) {
            if (destroyed) return;
            lastEventPayload = payload && typeof payload === "object" ? payload : {};
            browser.clearTimeout(debounceTimer);
            debounceTimer = browser.setTimeout(() => {
                const cur = lastEventPayload;
                lastEventPayload = {};
                refreshAll(cur, { notify: true });
            }, DEBOUNCE_MS);
        }

        function onVisibilityOrFocus() {
            if (document.visibilityState === "visible") {
                refreshAll({ event: "tab_resume" }, { notify: true });
            }
        }

        function onOnline() {
            refreshAll({ event: "network_online" }, { notify: true });
        }

        const unsubs = [];
        if (busService && typeof busService.subscribe === "function") {
            try {
                const u1 = busService.subscribe("tp_request/updated", (payload) => {
                    scheduleInvalidate(payload || {});
                });
                const u2 = busService.subscribe("tp_hr_attendance/correction_updated", (payload) => {
                    scheduleInvalidate(payload || {});
                });
                for (const fn of [u1, u2]) {
                    if (typeof fn === "function") {
                        unsubs.push(fn);
                    }
                }
                if (typeof busService.addEventListener === "function") {
                    const onBusReconnect = () => {
                        refreshAll({ event: "bus_reconnect" }, { notify: true });
                    };
                    busService.addEventListener("BUS:CONNECT", onBusReconnect);
                    busService.addEventListener("BUS:RECONNECT", onBusReconnect);
                    unsubs.push(() => {
                        busService.removeEventListener("BUS:CONNECT", onBusReconnect);
                        busService.removeEventListener("BUS:RECONNECT", onBusReconnect);
                    });
                }
                busService.start?.();
            } catch {
                // Bus unavailable in isolated mocked test environments.
            }
        }

        if (typeof document !== "undefined" && typeof window !== "undefined") {
            document.addEventListener("visibilitychange", onVisibilityOrFocus);
            window.addEventListener("focus", onVisibilityOrFocus);
            window.addEventListener("online", onOnline);
            pollTimer = browser.setInterval(() => {
                if (document.visibilityState === "visible" && navigator.onLine !== false) {
                    refreshAll({ event: "fallback_poll" }, { notify: false });
                }
            }, FALLBACK_POLL_MS);
        }

        // Seed canonical counts immediately on session start without waiting for a bus event.
        refreshAll({ event: "session_init" }, { notify: false });

        return {
            state,
            refreshSidebar,
            refreshAttendance,
            refreshAll,
            refreshNow(payload = {}) {
                return refreshAll(payload, { notify: true });
            },
            onInvalidate(callback) {
                if (typeof callback !== "function") {
                    return () => {};
                }
                listeners.add(callback);
                return () => listeners.delete(callback);
            },
            destroy() {
                destroyed = true;
                sidebarSeq++;
                attSeq++;
                browser.clearTimeout(debounceTimer);
                browser.clearInterval(pollTimer);
                for (const fn of unsubs) {
                    fn();
                }
                if (typeof document !== "undefined" && typeof window !== "undefined") {
                    document.removeEventListener("visibilitychange", onVisibilityOrFocus);
                    window.removeEventListener("focus", onVisibilityOrFocus);
                    window.removeEventListener("online", onOnline);
                }
                listeners.clear();
            },
        };
    },
};

registry.category("services").add("tp_request_live", tpRequestLiveService);
