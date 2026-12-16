import { browser } from "@web/core/browser/browser";

const MOUSE_DRAG_THRESHOLD_PX = 6;
const TOUCH_HANDLE_DELAY_MS = 70;
const TOUCH_BODY_HOLD_DELAY_MS = 220;
const TOUCH_SCROLL_ABORT_PX = 9;
const MERGE_DWELL_MS = 340;
const MERGE_INNER_RATIO = 0.54; // Central 54% box triggers merge dwell; outer edges trigger reorder
const AUTO_SCROLL_EDGE_PX = 64;
const AUTO_SCROLL_MAX_STEP = 12;
const FLIP_DURATION_MS = 190;
const FLIP_EASING = "cubic-bezier(0.22, 1, 0.36, 1)";

function prefersReducedMotion() {
    try {
        return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
    } catch {
        return false;
    }
}

/**
 * Snapshot bounding rects of all tile DOM nodes inside `container` before mutating order.
 */
export function captureFlipPositions(container, selector = "[data-flip-id]") {
    const map = new Map();
    if (!container || prefersReducedMotion()) {
        return map;
    }
    const nodes = container.querySelectorAll(selector);
    for (const el of nodes) {
        const key = el.dataset.flipId;
        if (key) {
            map.set(key, el.getBoundingClientRect());
        }
    }
    return map;
}

/**
 * Smooth GPU-composited FLIP transition after OWL renders the new order with stable `t-key`.
 * Performs one batch read pass followed by one batch write pass (zero layout thrashing).
 */
export function animateFlipPositions(container, beforeMap, { selector = "[data-flip-id]", excludeId = "" } = {}) {
    if (!container || !beforeMap || !beforeMap.size || prefersReducedMotion()) {
        return;
    }
    browser.requestAnimationFrame(() => {
        const nodes = container.querySelectorAll(selector);
        const toAnimate = [];
        for (const el of nodes) {
            const key = el.dataset.flipId;
            if (!key || key === excludeId) {
                continue;
            }
            const prev = beforeMap.get(key);
            if (!prev) {
                continue;
            }
            const next = el.getBoundingClientRect();
            const dx = prev.left - next.left;
            const dy = prev.top - next.top;
            if (Math.abs(dx) < 0.75 && Math.abs(dy) < 0.75) {
                continue;
            }
            toAnimate.push({ el, dx, dy });
        }
        if (!toAnimate.length) {
            return;
        }
        // Invert pass
        for (const { el, dx, dy } of toAnimate) {
            el.style.transition = "none";
            el.style.transform = `translate3d(${dx}px, ${dy}px, 0)`;
        }
        // Single style flush for all animated siblings
        void container.offsetWidth;
        // Play pass
        for (const { el } of toAnimate) {
            el.style.transition = `transform ${FLIP_DURATION_MS}ms ${FLIP_EASING}`;
            el.style.transform = "translate3d(0, 0, 0)";
            const cleanup = () => {
                el.style.transition = "";
                el.style.transform = "";
                el.removeEventListener("transitionend", cleanup);
            };
            el.addEventListener("transitionend", cleanup, { once: true });
            browser.setTimeout(cleanup, FLIP_DURATION_MS + 60);
        }
    });
}

/**
 * Dedicated 60fps Pointer/Touch drag engine for Home Layout Editor.
 *
 * Guarantees:
 * - Zero OWL DOM node cloning/mutation inside reactive containers.
 * - Floating GPU ghost updated strictly via `requestAnimationFrame` (`translate3d`).
 * - Clear disambiguation between click, reorder, merge-into-folder (inner zone + dwell),
 *   drop onto new section zone, drag from catalog drawer, and drag out of folder popup.
 * - Smooth edge auto-scrolling inside nearest scrollable container without jitter.
 * - 100% listener/timer/rAF cleanup on drop, Esc, blur, visibilitychange, or destroy.
 */
export class HomeDragController {
    constructor(callbacks) {
        this.cb = callbacks || {};
        this._pending = null;
        this._active = null;
        this._holdTimer = null;
        this._mergeTimer = null;
        this._rafId = null;
        this._destroyed = false;
        this._justDraggedUntil = 0;

        this._onPointerMove = this._onPointerMove.bind(this);
        this._onPointerUp = this._onPointerUp.bind(this);
        this._onPointerCancel = this._onPointerCancel.bind(this);
        this._onKeyDown = this._onKeyDown.bind(this);
        this._onWindowBlur = this._onWindowBlur.bind(this);
        this._onVisibilityChange = this._onVisibilityChange.bind(this);
        this._onTouchMove = this._onTouchMove.bind(this);
        this._onFrame = this._onFrame.bind(this);
    }

    get isDragging() {
        return Boolean(this._active);
    }

    get suppressNextClick() {
        return Date.now() < this._justDraggedUntil;
    }

    get _doc() {
        return browser.document || globalThis.document;
    }

    get _win() {
        return browser.window || globalThis;
    }

    /**
     * Begin tracking a potential drag from:
     * - `sourceType: "grid_item"` (shortcut or folder on Home grid)
     * - `sourceType: "folder_child"` (shortcut inside an open folder popup)
     * - `sourceType: "catalog_item"` (item dragged out of "Thêm ứng dụng" drawer)
     */
    start(ev, meta) {
        if (this._destroyed || !ev || ev.isPrimary === false) {
            return;
        }
        const isTouch = ev.pointerType === "touch";
        if (!isTouch && ev.button !== 0) {
            return;
        }
        if (!meta || !this.cb.canStart?.()) {
            return;
        }
        // Ignore clicks on explicit action buttons (e.g. 3-dot menu, rename input)
        if (!meta.fromHandle && ev.target?.closest?.("[data-no-drag], button.tp-tile-menu-btn, input, textarea, select")) {
            return;
        }

        ev.stopPropagation();
        if (!isTouch && ev.cancelable) {
            ev.preventDefault();
        }

        this.cancel("restart");

        const originEl = meta.originEl || ev.currentTarget;
        const rect = originEl?.getBoundingClientRect?.() || {
            left: ev.clientX - 70,
            top: ev.clientY - 36,
            width: 156,
            height: 82,
        };

        this._pending = {
            pointerId: ev.pointerId,
            pointerType: ev.pointerType || "mouse",
            startX: ev.clientX,
            startY: ev.clientY,
            lastX: ev.clientX,
            lastY: ev.clientY,
            offsetX: Math.max(18, Math.min(rect.width - 18, ev.clientX - rect.left)),
            offsetY: Math.max(16, Math.min(rect.height - 16, ev.clientY - rect.top)),
            width: Math.max(120, Math.min(240, rect.width)),
            height: Math.max(58, Math.min(110, rect.height)),
            meta,
            holdReady: !isTouch,
        };

        this._bindGlobalListeners(isTouch);

        if (isTouch) {
            const delay = meta.fromHandle ? TOUCH_HANDLE_DELAY_MS : TOUCH_BODY_HOLD_DELAY_MS;
            this._holdTimer = browser.setTimeout(() => {
                this._holdTimer = null;
                if (this._pending && !this._destroyed) {
                    this._pending.holdReady = true;
                    this._activate();
                }
            }, delay);
        }
    }

    _bindGlobalListeners(isTouch) {
        const win = this._win;
        const doc = this._doc;
        win?.addEventListener?.("pointermove", this._onPointerMove, { capture: true });
        win?.addEventListener?.("pointerup", this._onPointerUp, { capture: true });
        win?.addEventListener?.("pointercancel", this._onPointerCancel, { capture: true });
        win?.addEventListener?.("keydown", this._onKeyDown, { capture: true });
        win?.addEventListener?.("blur", this._onWindowBlur);
        doc?.addEventListener?.("visibilitychange", this._onVisibilityChange);
        if (isTouch) {
            win?.addEventListener?.("touchmove", this._onTouchMove, { passive: false });
        }
    }

    _unbindGlobalListeners() {
        const win = this._win;
        const doc = this._doc;
        win?.removeEventListener?.("pointermove", this._onPointerMove, { capture: true });
        win?.removeEventListener?.("pointerup", this._onPointerUp, { capture: true });
        win?.removeEventListener?.("pointercancel", this._onPointerCancel, { capture: true });
        win?.removeEventListener?.("keydown", this._onKeyDown, { capture: true });
        win?.removeEventListener?.("blur", this._onWindowBlur);
        doc?.removeEventListener?.("visibilitychange", this._onVisibilityChange);
        win?.removeEventListener?.("touchmove", this._onTouchMove, { passive: false });
    }

    _onTouchMove(ev) {
        if (this._active && ev.cancelable) {
            ev.preventDefault();
        }
    }

    _onPointerMove(ev) {
        const sess = this._active || this._pending;
        if (!sess) {
            return;
        }
        if (sess.pointerId !== undefined && ev.pointerId !== undefined && ev.pointerId !== sess.pointerId) {
            return;
        }
        sess.lastX = ev.clientX;
        sess.lastY = ev.clientY;

        if (!this._active) {
            const dist = Math.hypot(ev.clientX - sess.startX, ev.clientY - sess.startY);
            if (sess.pointerType === "touch") {
                if (!sess.holdReady && dist > TOUCH_SCROLL_ABORT_PX) {
                    this.cancel("touch-scroll");
                    return;
                }
                if (sess.holdReady) {
                    this._activate();
                }
                return;
            }
            if (dist < MOUSE_DRAG_THRESHOLD_PX) {
                return;
            }
            this._activate();
            return;
        }

        if (ev.cancelable) {
            ev.preventDefault();
        }
        this._active.dirty = true;
    }

    _onPointerUp(ev) {
        const sess = this._active || this._pending;
        if (!sess) {
            return;
        }
        if (sess.pointerId !== undefined && ev.pointerId !== undefined && ev.pointerId !== sess.pointerId) {
            return;
        }
        sess.lastX = ev.clientX;
        sess.lastY = ev.clientY;

        if (!this._active) {
            this.cancel("click");
            return;
        }

        this._evaluateHitTarget();
        const active = this._active;
        const dropIntent = active.mergeConfirmed
            ? {
                  kind: "merge",
                  targetItemId: active.mergeTargetId,
                  source: active.meta,
              }
            : active.lastIntent
            ? { ...active.lastIntent, source: active.meta }
            : null;

        this._teardown();
        this._justDraggedUntil = Date.now() + 260;

        if (dropIntent) {
            this.cb.onDrop?.(dropIntent);
        } else {
            this.cb.onCancel?.("no-target");
        }
    }

    _onPointerCancel() {
        this.cancel("pointercancel");
    }

    _onKeyDown(ev) {
        if (ev.key === "Escape" && (this._active || this._pending)) {
            if (ev.cancelable) {
                ev.preventDefault();
            }
            ev.stopPropagation();
            this.cancel("escape");
        }
    }

    _onWindowBlur() {
        if (this._active || this._pending) {
            this.cancel("blur");
        }
    }

    _onVisibilityChange() {
        if (this._doc?.visibilityState === "hidden" && (this._active || this._pending)) {
            this.cancel("visibility");
        }
    }

    _createGhost(pending) {
        const doc = this._doc;
        const ghost = doc.createElement("div");
        const isBlock = pending.meta.sourceType === "home_block";
        const isKpi = pending.meta.sourceType === "kpi_card";
        ghost.className = `tp-home-drag-ghost${isBlock ? " is-block-ghost" : ""}${isKpi ? " is-kpi-ghost" : ""}`;
        ghost.dataset.palette = pending.meta.palette || "office";
        ghost.setAttribute("aria-hidden", "true");
        if (isBlock) {
            ghost.style.width = "260px";
            ghost.style.minHeight = "52px";
        } else {
            ghost.style.width = `${pending.width}px`;
            ghost.style.minHeight = `${pending.height}px`;
        }

        const badge = doc.createElement("span");
        badge.className = "tp-drag-ghost-badge";
        badge.textContent = isBlock
            ? "Di chuyển khối"
            : isKpi
            ? "Thẻ chỉ số"
            : pending.meta.kind === "folder"
            ? "Nhóm"
            : "Di chuyển";

        const title = doc.createElement("span");
        title.className = "tp-drag-ghost-title";
        title.textContent = String(pending.meta.label || "");

        const hint = doc.createElement("span");
        hint.className = "tp-drag-ghost-hint";
        hint.textContent = "";

        ghost.append(badge, title, hint);
        return ghost;
    }

    _activate() {
        const pending = this._pending;
        if (!pending || this._destroyed || !this.cb.canStart?.()) {
            this.cancel("blocked");
            return;
        }
        const doc = this._doc;
        const ghostEl = this._createGhost(pending);
        doc.body.appendChild(ghostEl);
        doc.body.classList.add("o_tp_home_dragging");

        this._active = {
            ...pending,
            ghostEl,
            hintEl: ghostEl.querySelector(".tp-drag-ghost-hint"),
            dirty: true,
            lastIntent: null,
            mergeCandidateId: null,
            mergeTargetId: null,
            mergeConfirmed: false,
            extractedFolder: false,
        };
        this._pending = null;

        this.cb.onDragStart?.(this._active.meta);
        this._positionGhost();
        this._evaluateHitTarget();
        this._rafId = browser.requestAnimationFrame?.(this._onFrame) || null;
    }

    _positionGhost() {
        if (!this._active?.ghostEl) {
            return;
        }
        const { lastX, lastY, offsetX, offsetY, ghostEl } = this._active;
        const x = Math.round(lastX - offsetX);
        const y = Math.round(lastY - offsetY);
        ghostEl.style.transform = `translate3d(${x}px, ${y}px, 0) scale(1.035)`;
    }

    _clearMergeDwell() {
        if (this._mergeTimer) {
            browser.clearTimeout(this._mergeTimer);
            this._mergeTimer = null;
        }
        if (this._active) {
            this._active.mergeCandidateId = null;
            this._active.mergeTargetId = null;
            this._active.mergeConfirmed = false;
            if (this._active.hintEl) {
                this._active.hintEl.textContent = "";
            }
            this._active.ghostEl?.classList.remove("is-merging");
        }
        this.cb.onHoverState?.({ mergeTargetId: null, dropTarget: null });
    }

    _setMergeHint(text, isConfirmed) {
        if (!this._active?.hintEl) {
            return;
        }
        this._active.hintEl.textContent = text || "";
        this._active.ghostEl?.classList.toggle("is-merging", Boolean(isConfirmed));
    }

    _autoScrollStep() {
        if (!this._active) {
            return;
        }
        const scrollEl = this.cb.getScrollContainer?.();
        if (!scrollEl) {
            return;
        }
        const rect = scrollEl.getBoundingClientRect();
        const y = this._active.lastY;
        let delta = 0;
        if (y < rect.top + AUTO_SCROLL_EDGE_PX) {
            const ratio = Math.max(0, 1 - (y - rect.top) / AUTO_SCROLL_EDGE_PX);
            delta = -Math.ceil(ratio * AUTO_SCROLL_MAX_STEP);
        } else if (y > rect.bottom - AUTO_SCROLL_EDGE_PX) {
            const ratio = Math.max(0, 1 - (rect.bottom - y) / AUTO_SCROLL_EDGE_PX);
            delta = Math.ceil(ratio * AUTO_SCROLL_MAX_STEP);
        }
        if (delta !== 0) {
            const prev = scrollEl.scrollTop;
            scrollEl.scrollTop += delta;
            if (scrollEl.scrollTop !== prev) {
                this._active.dirty = true;
            }
        }
    }

    _evaluateHitTarget() {
        const active = this._active;
        if (!active) {
            return;
        }
        const doc = this._doc;
        const { lastX, lastY, meta } = active;

        // 0a. KPI Card drag-reorder inside `.tp-home-kpi-grid` (60fps FLIP!)
        if (meta.sourceType === "kpi_card") {
            const el = doc.elementFromPoint?.(lastX, lastY);
            const kpiEl = el?.closest?.("[data-kpi-drag-key]");
            if (kpiEl) {
                const targetKey = kpiEl.dataset.kpiDragKey;
                if (targetKey && targetKey !== meta.kpiKey) {
                    const rect = kpiEl.getBoundingClientRect();
                    const side = lastX > rect.left + rect.width / 2 ? "after" : "before";
                    const nextIntent = { kind: "kpi_reorder", sourceKey: meta.kpiKey, targetKey, side };
                    const changed =
                        !active.lastIntent ||
                        active.lastIntent.targetKey !== targetKey ||
                        active.lastIntent.side !== side;
                    active.lastIntent = nextIntent;
                    this._setMergeHint(side === "after" ? "Đặt sau thẻ này" : "Đặt trước thẻ này", false);
                    if (changed) {
                        this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: false, dropTarget: nextIntent });
                        this.cb.onLiveKpiReorderPreview?.(meta.kpiKey, targetKey, side);
                    }
                    return;
                }
                if (targetKey === meta.kpiKey) {
                    active.lastIntent = { kind: "kpi_reorder", sourceKey: meta.kpiKey, targetKey: meta.kpiKey, side: "before" };
                    this._setMergeHint("", false);
                    return;
                }
            }
            return;
        }

        // 0b. Whole-Home Block drag-reorder (`banner`, `kpi_bar`, `apps`, `agenda`, `bar_chart`, `donut_chart`)
        if (meta.sourceType === "home_block") {
            const el = doc.elementFromPoint?.(lastX, lastY);
            const blockEl = el?.closest?.("[data-home-block-key]");
            if (blockEl) {
                const targetKey = blockEl.dataset.homeBlockKey;
                if (targetKey && targetKey !== meta.blockKey) {
                    const rect = blockEl.getBoundingClientRect();
                    const relY = (lastY - rect.top) / Math.max(1, rect.height);
                    const relX = (lastX - rect.left) / Math.max(1, rect.width);
                    // Side-by-side blocks also respect horizontal midpoint; stacked blocks use vertical midpoint
                    const side = rect.width < 900 && Math.abs(relY - 0.5) < 0.25
                        ? (relX > 0.5 ? "after" : "before")
                        : (relY > 0.5 ? "after" : "before");
                    const nextIntent = {
                        kind: "block_reorder",
                        sourceKey: meta.blockKey,
                        targetKey,
                        side,
                    };
                    const changed =
                        !active.lastIntent ||
                        active.lastIntent.targetKey !== targetKey ||
                        active.lastIntent.side !== side;
                    active.lastIntent = nextIntent;
                    this._setMergeHint(side === "after" ? "Đặt sau khối này" : "Đặt trước khối này", false);
                    if (changed) {
                        this.cb.onHoverState?.({
                            mergeTargetId: null,
                            newSectionHover: false,
                            dropTarget: nextIntent,
                            blockDropKey: targetKey,
                            blockDropSide: side,
                        });
                    }
                    return;
                }
                if (targetKey === meta.blockKey) {
                    active.lastIntent = { kind: "block_reorder", sourceKey: meta.blockKey, targetKey: meta.blockKey, side: "before" };
                    this._setMergeHint("", false);
                    this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: false, dropTarget: null, blockDropKey: "", blockDropSide: "" });
                    return;
                }
            }
            return;
        }

        // If dragging a child out of an open folder popup, detect pointer leaving popup bounds!
        if (meta.sourceType === "folder_child" && !active.extractedFolder) {
            const popupEl = doc.querySelector(".tp-folder-popup-card");
            if (popupEl) {
                const pr = popupEl.getBoundingClientRect();
                const margin = 16;
                const outside =
                    lastX < pr.left - margin ||
                    lastX > pr.right + margin ||
                    lastY < pr.top - margin ||
                    lastY > pr.bottom + margin;
                if (outside) {
                    active.extractedFolder = true;
                    this.cb.onExtractOutOfFolder?.(meta);
                }
            }
        }

        // Hit-test underlying drop zones (ghost has `pointer-events: none`)
        const el = doc.elementFromPoint?.(lastX, lastY);
        if (!el) {
            return;
        }

        // 1. Check drop onto "+ Tạo vùng ứng dụng mới" zone
        const newSecZone = el.closest?.("[data-new-section-drop]");
        if (newSecZone) {
            this._clearMergeDwell();
            active.lastIntent = { kind: "new_section" };
            this._setMergeHint("Thả để tạo vùng mới", false);
            this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: true, dropTarget: active.lastIntent });
            return;
        }

        // 2. Check drop inside open folder grid (when dragging folder child inside popup)
        const folderChildNode = el.closest?.("[data-folder-child-id]");
        const folderGridEl = el.closest?.("[data-folder-grid-id]");
        if (folderGridEl && meta.kind === "shortcut") {
            const targetFolderId = folderGridEl.dataset.folderGridId;
            this._clearMergeDwell();
            if (folderChildNode && folderChildNode.dataset.folderChildId !== meta.itemId) {
                const rect = folderChildNode.getBoundingClientRect();
                const idx = Number(folderChildNode.dataset.childIndex || 0);
                const after = lastX > rect.left + rect.width / 2;
                active.lastIntent = {
                    kind: "folder_reorder",
                    folderId: targetFolderId,
                    index: after ? idx + 1 : idx,
                };
            } else {
                const count = folderGridEl.querySelectorAll("[data-folder-child-id]").length;
                active.lastIntent = {
                    kind: "folder_reorder",
                    folderId: targetFolderId,
                    index: count,
                };
            }
            this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: false, dropTarget: active.lastIntent });
            return;
        }

        // 3. Check hover over a grid tile (`[data-grid-item-id]`)
        const tileEl = el.closest?.("[data-grid-item-id]");
        if (tileEl) {
            const targetItemId = tileEl.dataset.gridItemId;
            const targetKind = tileEl.dataset.gridItemKind || "shortcut";
            const targetSectionId = tileEl.dataset.sectionId || "sec_main";
            const targetIndex = Number(tileEl.dataset.itemIndex || 0);
            const targetLabel = tileEl.dataset.itemLabel || "";

            if (targetItemId === meta.itemId) {
                this._clearMergeDwell();
                active.lastIntent = { kind: "section_move", sectionId: targetSectionId, index: targetIndex };
                return;
            }

            const rect = tileEl.getBoundingClientRect();
            const relX = (lastX - rect.left) / Math.max(1, rect.width);
            const relY = (lastY - rect.top) / Math.max(1, rect.height);
            const pad = (1 - MERGE_INNER_RATIO) / 2;
            const inInnerCenter = relX >= pad && relX <= 1 - pad && relY >= pad && relY <= 1 - pad;

            // Merge allowed ONLY when dragging a shortcut (never a folder!) onto another shortcut or folder
            const canMerge = meta.kind === "shortcut" && inInnerCenter;
            if (canMerge) {
                if (active.mergeCandidateId !== targetItemId) {
                    if (this._mergeTimer) {
                        browser.clearTimeout(this._mergeTimer);
                    }
                    active.mergeCandidateId = targetItemId;
                    active.mergeTargetId = null;
                    active.mergeConfirmed = false;
                    this._setMergeHint(
                        targetKind === "folder" ? `Giữ để thêm vào "${targetLabel}"` : "Giữ để tạo nhóm…",
                        false
                    );
                    this._mergeTimer = browser.setTimeout(() => {
                        this._mergeTimer = null;
                        if (this._active && this._active.mergeCandidateId === targetItemId) {
                            this._active.mergeConfirmed = true;
                            this._active.mergeTargetId = targetItemId;
                            this._setMergeHint(
                                targetKind === "folder" ? `Thả vào nhóm "${targetLabel}"` : "Thả để gom thành nhóm",
                                true
                            );
                            this.cb.onHoverState?.({
                                mergeTargetId: targetItemId,
                                newSectionHover: false,
                                dropTarget: { kind: "merge", targetItemId },
                            });
                        }
                    }, MERGE_DWELL_MS);
                }
                // Keep a safe fallback reorder intent if user releases BEFORE dwell completes
                const after = relX > 0.5;
                active.lastIntent = {
                    kind: "section_move",
                    sectionId: targetSectionId,
                    index: after ? targetIndex + 1 : targetIndex,
                };
                return;
            }

            // Outer zone -> immediate reorder preview!
            if (active.mergeCandidateId || active.mergeConfirmed) {
                this._clearMergeDwell();
            }
            const after = relX > 0.5;
            const nextIntent = {
                kind: "section_move",
                sectionId: targetSectionId,
                index: after ? targetIndex + 1 : targetIndex,
                hoverItemId: targetItemId,
                side: after ? "after" : "before",
            };
            const changed =
                !active.lastIntent ||
                active.lastIntent.kind !== nextIntent.kind ||
                active.lastIntent.sectionId !== nextIntent.sectionId ||
                active.lastIntent.index !== nextIntent.index;
            active.lastIntent = nextIntent;
            this._setMergeHint("", false);
            if (changed) {
                this.cb.onHoverState?.({
                    mergeTargetId: null,
                    newSectionHover: false,
                    dropTarget: nextIntent,
                });
                // Live sibling reorder preview for grid items (with FLIP!)
                if (meta.sourceType === "grid_item") {
                    this.cb.onLiveReorderPreview?.(meta.itemId, targetSectionId, nextIntent.index);
                }
            }
            return;
        }

        // 4. Check hover over an empty area of a section grid (`[data-drop-section-id]`)
        const secEl = el.closest?.("[data-drop-section-id]");
        if (secEl) {
            const targetSectionId = secEl.dataset.dropSectionId;
            if (active.mergeCandidateId || active.mergeConfirmed) {
                this._clearMergeDwell();
            }
            const count = secEl.querySelectorAll("[data-grid-item-id]").length;
            active.lastIntent = { kind: "section_move", sectionId: targetSectionId, index: count };
            this._setMergeHint("", false);
            this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: false, dropTarget: active.lastIntent });
            return;
        }

        // Outside valid drop targets (e.g. over navbar / AI FAB / chart) -> clear drop preview
        if (active.mergeCandidateId || active.mergeConfirmed) {
            this._clearMergeDwell();
        }
        active.lastIntent = null;
        this._setMergeHint("", false);
        this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: false, dropTarget: null, blockDropKey: "", blockDropSide: "" });
    }

    _onFrame() {
        if (!this._active || this._destroyed) {
            this._rafId = null;
            return;
        }
        this._autoScrollStep();
        if (this._active.dirty) {
            this._active.dirty = false;
            this._positionGhost();
            this._evaluateHitTarget();
        }
        this._rafId = browser.requestAnimationFrame?.(this._onFrame) || null;
    }

    _teardown() {
        if (this._holdTimer) {
            browser.clearTimeout(this._holdTimer);
            this._holdTimer = null;
        }
        if (this._mergeTimer) {
            browser.clearTimeout(this._mergeTimer);
            this._mergeTimer = null;
        }
        if (this._rafId) {
            browser.cancelAnimationFrame?.(this._rafId);
            this._rafId = null;
        }
        this._unbindGlobalListeners();
        if (this._active?.ghostEl) {
            this._active.ghostEl.remove();
        }
        this._doc?.body?.classList?.remove("o_tp_home_dragging");
        this._pending = null;
        this._active = null;
        this.cb.onHoverState?.({ mergeTargetId: null, newSectionHover: false, dropTarget: null, blockDropKey: "", blockDropSide: "" });
        this.cb.onDragEnd?.();
    }

    cancel(reason = "cancel") {
        const wasActive = Boolean(this._active);
        this._teardown();
        if (wasActive) {
            this.cb.onCancel?.(reason);
        }
    }

    destroy() {
        this._destroyed = true;
        this.cancel("destroy");
    }
}
