import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";

/**
 * HR-SCROLL-001: one-row tab strips (form notebooks, app switcher tabs) scroll sideways with a plain mouse
 * wheel, not only with Shift+wheel or a trackpad. The wheel is taken only while the strip can still move in
 * that direction; at either end the page scrolls as usual. Wide tables/lists are never matched (they keep
 * vertical page scrolling); a block opts in with ``data-tp-hscroll``.
 */
export const HSCROLL_STRIPS = ".o_notebook_headers .nav, .o_notebook .nav-tabs, .tp-apps-tabs, [data-tp-hscroll]";

export function horizontalStripFor(target) {
    const strip = target instanceof Element ? target.closest(HSCROLL_STRIPS) : null;
    return strip && strip.scrollWidth > strip.clientWidth + 1 ? strip : null;
}

/** Pixels of one wheel event along Y, whatever the delta mode (pixel / line / page). */
export function wheelPixels(ev, pageSize) {
    if (ev.deltaMode === 1) {
        return ev.deltaY * 16;
    }
    if (ev.deltaMode === 2) {
        return ev.deltaY * pageSize;
    }
    return ev.deltaY;
}

/** Returns the new scrollLeft, or ``null`` when the event should keep its default behaviour. */
export function nextScrollLeft(strip, ev) {
    if (ev.ctrlKey || ev.shiftKey || ev.altKey || ev.metaKey) {
        return null; // zoom or native sideways scrolling
    }
    if (Math.abs(ev.deltaX) >= Math.abs(ev.deltaY)) {
        return null; // trackpad / tilt wheel: already horizontal
    }
    const max = strip.scrollWidth - strip.clientWidth;
    const next = Math.max(0, Math.min(max, strip.scrollLeft + wheelPixels(ev, strip.clientWidth)));
    return Math.abs(next - strip.scrollLeft) < 1 ? null : next;
}

export const hscrollWheelService = {
    start() {
        browser.addEventListener(
            "wheel",
            (ev) => {
                if (ev.defaultPrevented) {
                    return;
                }
                const strip = horizontalStripFor(ev.target);
                const next = strip && nextScrollLeft(strip, ev);
                if (next !== null && next !== undefined && strip) {
                    strip.scrollLeft = next;
                    ev.preventDefault();
                }
            },
            { passive: false, capture: true }
        );
        // A tab clicked at the edge of a scrolled strip comes fully into view.
        browser.addEventListener(
            "click",
            (ev) => {
                const link = ev.target instanceof Element ? ev.target.closest(".nav-link") : null;
                if (link && horizontalStripFor(link)) {
                    link.scrollIntoView({ block: "nearest", inline: "nearest" });
                }
            },
            { capture: true }
        );
    },
};

registry.category("services").add("tp_hscroll_wheel", hscrollWheelService);
