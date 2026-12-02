/** @odoo-module **/
import { onMounted, onPatched, onWillStart, onWillUnmount, signal } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { browser } from "@web/core/browser/browser";

const FONT_STACK = "'Inter', 'Be Vietnam Pro', 'Segoe UI', system-ui, -apple-system, sans-serif";

export function isReducedMotion() {
    try {
        if (browser.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
            return true;
        }
        const raw = browser.localStorage?.getItem("tp_request.prefs.v1");
        if (raw && JSON.parse(raw)?.motion === "reduced") {
            return true;
        }
    } catch {
        // Ignore storage read failures
    }
    return false;
}

let chartLoadPromise = null;

export function loadChartJs() {
    if (typeof Chart !== "undefined") {
        return Promise.resolve(true);
    }
    if (!chartLoadPromise) {
        chartLoadPromise = loadBundle("web.chartjs_lib").then(
            () => typeof Chart !== "undefined",
            () => {
                chartLoadPromise = null;
                return false;
            }
        );
    }
    return chartLoadPromise;
}

/**
 * Per-instance Chart.js defaults (never mutating global Chart.defaults).
 */
export function buildChartOptions(extra = {}) {
    const reduced = isReducedMotion();
    return {
        responsive: true,
        maintainAspectRatio: false,
        animation: reduced ? false : { duration: 450, easing: "easeOutQuart" },
        transitions: reduced
            ? { active: { animation: { duration: 0 } }, resize: { animation: { duration: 0 } } }
            : {
                  active: { animation: { duration: 210, easing: "easeOutCubic" } },
                  resize: { animation: { duration: 0 } },
              },
        interaction: {
            mode: "index",
            intersect: false,
            events: ["mousemove", "mouseout", "click", "touchstart", "touchmove"],
        },
        ...extra,
        plugins: {
            tooltip: {
                enabled: true,
                backgroundColor: "#0F172A",
                titleColor: "#F8FAFC",
                bodyColor: "#E2E8F0",
                footerColor: "#CBD5E1",
                borderColor: "rgba(148, 163, 184, 0.28)",
                borderWidth: 1,
                cornerRadius: 10,
                padding: { x: 12, y: 9 },
                titleFont: { family: FONT_STACK, size: 12.5, weight: "700" },
                bodyFont: { family: FONT_STACK, size: 12, weight: "500" },
                footerFont: { family: FONT_STACK, size: 12, weight: "700" },
                displayColors: true,
                boxWidth: 10,
                boxHeight: 10,
                boxPadding: 5,
                ...(extra.plugins?.tooltip || {}),
            },
            legend: {
                display: true,
                position: "bottom",
                labels: {
                    usePointStyle: true,
                    pointStyle: "rectRounded",
                    boxWidth: 10,
                    boxHeight: 10,
                    padding: 14,
                    color: "#334155",
                    font: { family: FONT_STACK, size: 12, weight: "600" },
                },
                ...(extra.plugins?.legend || {}),
            },
            ...(extra.plugins || {}),
        },
    };
}

function drawRoundedRect(ctx, x, y, w, h, r) {
    const rad = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.lineTo(x + w - rad, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
    ctx.lineTo(x + w, y + h - rad);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
    ctx.lineTo(x + rad, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
    ctx.lineTo(x, y + rad);
    ctx.quadraticCurveTo(x, y, x + rad, y);
    ctx.closePath();
}

function fitEllipsis(ctx, text, maxWidth) {
    const str = String(text || "");
    if (maxWidth <= 20) return "";
    if (ctx.measureText(str).width <= maxWidth) return str;
    let lo = 0;
    let hi = str.length;
    while (lo < hi) {
        const mid = Math.ceil((lo + hi) / 2);
        if (ctx.measureText(`${str.slice(0, mid)}…`).width <= maxWidth) {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }
    return `${str.slice(0, Math.max(lo, 1))}…`;
}

/**
 * Scoped Chart.js inline plugin rendering crisp above-bar Vietnamese labels,
 * full-width track rails, and right-aligned "count (pct%)" readouts.
 */
export function createRankedBarsPlugin() {
    return {
        id: "tpRequestRankedBars",
        beforeDatasetsDraw(chart) {
            const metaRows = chart.config?.options?.tpMetaRows;
            if (!Array.isArray(metaRows) || !metaRows.length) return;
            const meta = chart.getDatasetMeta(0);
            if (!meta?.data?.length || !chart.chartArea) return;
            const { ctx, chartArea } = chart;
            const trackW = Math.max(chartArea.right - chartArea.left, 0);
            ctx.save();
            ctx.fillStyle = "#F1F5F9";
            meta.data.forEach((bar) => {
                const bh = Math.max(bar.height || 10, 8);
                drawRoundedRect(ctx, chartArea.left, bar.y - bh / 2, trackW, bh, 5);
                ctx.fill();
            });
            ctx.restore();
        },
        afterDatasetsDraw(chart) {
            const metaRows = chart.config?.options?.tpMetaRows;
            if (!Array.isArray(metaRows) || !metaRows.length) return;
            const meta = chart.getDatasetMeta(0);
            if (!meta?.data?.length || !chart.chartArea) return;
            const { ctx, chartArea } = chart;
            const totalW = Math.max(chartArea.right - chartArea.left, 0);
            const isCompactCanvas = chart.height < 140;
            ctx.save();
            meta.data.forEach((bar, idx) => {
                const row = metaRows[idx];
                if (!row) return;
                const bh = Math.max(bar.height || 9, 8);
                const textY = bar.y - bh / 2 - (isCompactCanvas ? 5 : 6);

                ctx.font = `700 12px ${FONT_STACK}`;
                ctx.fillStyle = "#0F172A";
                ctx.textAlign = "right";
                ctx.textBaseline = "bottom";
                const valText = row.valueLabel || "";
                const valW = ctx.measureText(valText).width;
                ctx.fillText(valText, chartArea.right, textY);

                ctx.font = `600 12.5px ${FONT_STACK}`;
                ctx.fillStyle = "#334155";
                ctx.textAlign = "left";
                const avail = Math.max(totalW - valW - 14, 40);
                const fitted = fitEllipsis(ctx, row.label, avail);
                ctx.fillText(fitted, chartArea.left, textY);
            });
            ctx.restore();
        },
    };
}

/**
 * OWL lifecycle hook wrapping a Chart.js instance with:
 * - in-place animated updates on filter changes
 * - silent updates on background LIVE_UPDATED refresh
 * - ResizeObserver for sidebar collapse/expand & viewport changes
 * - clean Chart.js bundle load recovery state
 */
export function useRequestChart(getSpec, onStatusChange) {
    const canvasRef = signal.ref();
    const state = {
        chart: null,
        canvas: null,
        signature: "",
        ready: false,
        failed: false,
        observer: null,
        observedParent: null,
        rafId: 0,
    };

    const destroy = () => {
        if (state.rafId) {
            cancelAnimationFrame(state.rafId);
            state.rafId = 0;
        }
        if (state.observer) {
            state.observer.disconnect();
            state.observer = null;
            state.observedParent = null;
        }
        if (state.chart) {
            state.chart.destroy();
            state.chart = null;
        }
        state.canvas = null;
        state.signature = "";
    };

    const attachObserver = (canvas) => {
        const parent = canvas?.parentElement;
        if (!parent || typeof ResizeObserver === "undefined") return;
        if (state.observedParent === parent && state.observer) return;
        if (state.observer) state.observer.disconnect();
        state.observedParent = parent;
        state.observer = new ResizeObserver(() => {
            if (state.rafId) cancelAnimationFrame(state.rafId);
            state.rafId = requestAnimationFrame(() => {
                state.rafId = 0;
                if (state.chart && state.canvas?.isConnected) {
                    state.chart.resize();
                }
            });
        });
        state.observer.observe(parent);
    };

    const sync = () => {
        if (!state.ready || typeof Chart === "undefined") return;
        const canvas = canvasRef();
        const spec = getSpec();
        if (!canvas || !spec) {
            if (state.chart) destroy();
            return;
        }

        const signature = spec.signature || JSON.stringify(spec.data);
        const updateMode = spec.updateMode || "active";
        attachObserver(canvas);

        if (state.chart && state.canvas === canvas && state.chart.config.type === spec.type) {
            if (state.signature === signature) return;
            state.signature = signature;
            state.chart.data.labels = spec.data.labels;
            state.chart.data.datasets = spec.data.datasets;
            state.chart.options = spec.options;
            const mode = isReducedMotion() || updateMode === "none" ? "none" : "active";
            state.chart.update(mode);
            return;
        }

        if (state.chart) state.chart.destroy();
        const freshSpec = {
            type: spec.type,
            data: spec.data,
            options: spec.options,
            plugins: spec.plugins || [],
        };
        if (isReducedMotion() && freshSpec.options) {
            freshSpec.options.animation = false;
        }
        Object.assign(state, {
            canvas,
            signature,
            chart: new Chart(canvas, freshSpec),
        });
    };

    onWillStart(async () => {
        const ok = await loadChartJs();
        state.ready = Boolean(ok);
        state.failed = !ok;
        onStatusChange?.({ ready: state.ready, failed: state.failed });
    });
    onMounted(sync);
    onPatched(sync);
    onWillUnmount(destroy);

    const retryLoad = async () => {
        chartLoadPromise = null;
        const ok = await loadChartJs();
        state.ready = Boolean(ok);
        state.failed = !ok;
        onStatusChange?.({ ready: state.ready, failed: state.failed });
        if (ok) sync();
        return ok;
    };

    return { ref: canvasRef, retryLoad, isFailed: () => state.failed };
}
