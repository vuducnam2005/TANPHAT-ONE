import { onMounted, onWillUnmount } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { useService } from "@web/core/utils/hooks";

/** Bus notification sent by the server-side ENTI sync (``tp.hr.attendance.source._tp_enti_notify``). */
export const LIVE_BUS_TYPE = "tp_hr_attendance/updated";
const MAX_MIDNIGHT_TIMER_MS = 6 * 60 * 60 * 1000;

/**
 * ENTI-ATTENDANCE-002 / ATT-OVERVIEW-ROLLOVER-001: keep attendance screens current without F5.
 *
 * - One server-side sync reads ENTI for everybody and notifies internal users on the bus when stored days change
 *   (``{source_id, at, dates, health?}``, no personal data). Browsers never call ENTI.
 * - A notification refreshes the screen (debounced) only when ``relevant(payload)`` says it touches what is shown.
 * - A fallback poll runs at ``pollMs`` while the tab is visible (with bounded exponential backoff on failures).
 * - Optional resume/network/rollover hooks check wall-clock midnight crossings and wake cleanly after tab hide,
 *   device sleep, BFCache restore, or offline -> online recovery without piling timers or subscriptions.
 *
 * ``refresh(opts)`` returns ``false`` when the screen is busy (loading, exporting…); pending work and rollover
 * flags are preserved and ``flush()`` runs once the screen is free. Call ``loaded(opts)`` on every success.
 */
export function useAttendanceLive({
    refresh,
    relevant = () => true,
    pollMs = 4000,
    debounceMs = 250,
    maxBackoffMs = 60000,
    maxFailures = 0,
    shouldRollover = null,
    listenResumeEvents = false,
    onOnline = null,
    onOffline = null,
    onBusState = null,
    onEvent = null,
}) {
    let bus = null;
    try {
        bus = useService("bus_service");
    } catch {
        bus = null; // No bus in this context: the visible-tab poll still keeps the screen current.
    }
    const live = {
        pending: false,
        pendingRollover: false,
        paused: false,
        destroyed: false,
        lastSuccess: Date.now(),
        lastAttempt: Date.now(),
        failures: 0,
        debounce: null,
        poll: null,
        midnight: null,
        unsubscribe: null,
        busHandlers: null,
    };

    function isOffline() {
        return Boolean(browser.navigator && browser.navigator.onLine === false);
    }

    function clearMidnightTimer() {
        if (live.midnight !== null) {
            browser.clearTimeout(live.midnight);
            live.midnight = null;
        }
    }

    function scheduleMidnight(msUntilNextDay) {
        clearMidnightTimer();
        if (
            live.destroyed ||
            live.paused ||
            !shouldRollover ||
            typeof msUntilNextDay !== "number" ||
            !Number.isFinite(msUntilNextDay)
        ) {
            return;
        }
        const delay = Math.min(MAX_MIDNIGHT_TIMER_MS, Math.max(1000, msUntilNextDay + 500));
        live.midnight = browser.setTimeout(() => {
            live.midnight = null;
            if (live.destroyed || live.paused) {
                return;
            }
            if (shouldRollover()) {
                trigger({ rollover: true });
            } else if (msUntilNextDay > MAX_MIDNIGHT_TIMER_MS - 1000) {
                // Multi-day kiosk / long-interval re-arm if still before midnight.
                trigger();
            }
        }, delay);
    }

    function trigger({ rollover = false } = {}) {
        if (live.destroyed || live.paused) {
            return;
        }
        browser.clearTimeout(live.debounce);
        live.debounce = null;
        const needRollover = Boolean(rollover || live.pendingRollover || shouldRollover?.());
        if (document.hidden || isOffline()) {
            live.pending = true;
            if (needRollover) {
                live.pendingRollover = true;
            }
            return;
        }
        live.pending = false;
        live.pendingRollover = false;
        live.lastAttempt = Date.now();
        if (refresh({ rollover: needRollover }) === false) {
            live.pending = true;
            if (needRollover) {
                live.pendingRollover = true;
            }
        }
    }

    function onNotify(payload) {
        const event = payload || {};
        if (live.destroyed || live.paused || !relevant(event)) {
            return;
        }
        onEvent?.(event);
        const needRollover = Boolean(shouldRollover?.());
        if (document.hidden || isOffline()) {
            live.pending = true;
            if (needRollover) {
                live.pendingRollover = true;
            }
            return;
        }
        browser.clearTimeout(live.debounce);
        live.debounce = browser.setTimeout(() => trigger({ rollover: needRollover }), debounceMs);
    }

    function checkWake({ forceIfRollover = true, staleMs = 2000 } = {}) {
        if (live.destroyed || live.paused || document.hidden || isOffline()) {
            return;
        }
        const needRollover = Boolean(forceIfRollover && shouldRollover?.());
        if (needRollover || live.pending || Date.now() - live.lastSuccess >= staleMs) {
            if (needRollover || (maxFailures && live.failures >= maxFailures)) {
                live.failures = 0;
            }
            trigger({ rollover: needRollover });
        }
    }

    function onVisibility() {
        if (!document.hidden) {
            checkWake({ staleMs: 2000 });
        }
    }

    function onFocus() {
        checkWake({ staleMs: pollMs });
    }

    function onPageShow(ev) {
        if (!ev?.persisted) {
            checkWake({ staleMs: pollMs });
            return;
        }
        checkWake({ staleMs: 0 });
    }

    function handleOnline() {
        if (live.destroyed) {
            return;
        }
        live.failures = 0;
        onOnline?.();
        if (!live.paused && !document.hidden) {
            trigger({ rollover: Boolean(shouldRollover?.()) });
        } else if (shouldRollover?.()) {
            live.pending = true;
            live.pendingRollover = true;
        }
    }

    function handleOffline() {
        if (live.destroyed) {
            return;
        }
        onOffline?.();
    }

    onMounted(() => {
        if (bus) {
            try {
                live.unsubscribe = bus.subscribe(LIVE_BUS_TYPE, onNotify);
                if (listenResumeEvents && typeof bus.addEventListener === "function") {
                    const onBusConnect = () => {
                        onBusState?.(true);
                        checkWake({ staleMs: 1000 });
                    };
                    const onBusDisconnect = () => {
                        onBusState?.(false);
                    };
                    bus.addEventListener("BUS:CONNECT", onBusConnect);
                    bus.addEventListener("BUS:RECONNECT", onBusConnect);
                    bus.addEventListener("BUS:DISCONNECT", onBusDisconnect);
                    live.busHandlers = { onBusConnect, onBusDisconnect };
                }
                bus.start();
            } catch {
                live.unsubscribe = null;
            }
        }
        live.poll = browser.setInterval(() => {
            if (live.destroyed || live.paused || document.hidden || isOffline()) {
                return;
            }
            if (maxFailures && live.failures >= maxFailures) {
                return;
            }
            const effectiveMs = live.failures > 0
                ? Math.min(maxBackoffMs, pollMs * (2 ** Math.min(live.failures, 4)))
                : pollMs;
            if (live.failures === 0 && shouldRollover?.()) {
                trigger({ rollover: true });
                return;
            }
            if (Date.now() - live.lastAttempt >= effectiveMs * 0.9) {
                trigger({ rollover: Boolean(shouldRollover?.()) });
            }
        }, pollMs);
        document.addEventListener("visibilitychange", onVisibility);
        if (listenResumeEvents) {
            browser.addEventListener("focus", onFocus);
            browser.addEventListener("pageshow", onPageShow);
            browser.addEventListener("online", handleOnline);
            browser.addEventListener("offline", handleOffline);
        }
    });

    onWillUnmount(() => {
        live.destroyed = true;
        if (typeof live.unsubscribe === "function") {
            live.unsubscribe();
        }
        if (bus && live.busHandlers && typeof bus.removeEventListener === "function") {
            bus.removeEventListener("BUS:CONNECT", live.busHandlers.onBusConnect);
            bus.removeEventListener("BUS:RECONNECT", live.busHandlers.onBusConnect);
            bus.removeEventListener("BUS:DISCONNECT", live.busHandlers.onBusDisconnect);
        }
        document.removeEventListener("visibilitychange", onVisibility);
        if (listenResumeEvents) {
            browser.removeEventListener("focus", onFocus);
            browser.removeEventListener("pageshow", onPageShow);
            browser.removeEventListener("online", handleOnline);
            browser.removeEventListener("offline", handleOffline);
        }
        browser.clearInterval(live.poll);
        browser.clearTimeout(live.debounce);
        clearMidnightTimer();
    });

    return {
        loaded({ msUntilNextDay = null } = {}) {
            // Preserve any pending flag/rollover queued while an older request was still in flight!
            const now = Date.now();
            live.lastSuccess = now;
            live.lastAttempt = now;
            live.failures = 0;
            scheduleMidnight(msUntilNextDay);
        },
        failed() {
            live.failures += 1;
            live.lastAttempt = Date.now();
            return {
                failures: live.failures,
                autoPaused: Boolean(maxFailures && live.failures >= maxFailures),
            };
        },
        pause() {
            live.paused = true;
            clearMidnightTimer();
            browser.clearTimeout(live.debounce);
            live.debounce = null;
        },
        resume({ triggerNow = false } = {}) {
            live.paused = false;
            live.failures = 0;
            if (triggerNow) {
                trigger({ rollover: Boolean(shouldRollover?.()) });
            }
        },
        flush() {
            // Never flush immediately after a failed attempt: exponential backoff owns retries.
            if (live.destroyed || live.paused || live.failures > 0) {
                return;
            }
            if (shouldRollover?.()) {
                live.pending = true;
                live.pendingRollover = true;
            }
            if (live.pending) {
                trigger({ rollover: live.pendingRollover });
            }
        },
    };
}
