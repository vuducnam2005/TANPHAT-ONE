import { browser } from "@web/core/browser/browser";
import { closestScrollableY } from "@web/core/utils/scrolling";
import {
    computeDepartmentDropSlot,
    computeEdgeScrollDelta,
    isDepartmentDropPointerValid,
} from "./department_reorder_rules";

const MOUSE_DRAG_THRESHOLD_PX = 6;
const TOUCH_HOLD_DELAY_MS = 160;
const TOUCH_SCROLL_ABORT_PX = 8;

/**
 * Dedicated pointer drag controller for department groups in HR grouped lists.
 * Never clones or mutates Owl-managed <tbody> / <tr> DOM nodes; uses a lightweight
 * floating preview pill and fixed drop-line indicator outside the table.
 */
export class DepartmentDragController {
    constructor(callbacks) {
        this.callbacks = callbacks || {};
        this.state = {
            dragging: false,
            draggingDeptId: 0,
        };
        this._pending = null;
        this._active = null;
        this._holdTimer = null;
        this._rafId = null;
        this._lastRafTs = 0;
        this._destroyed = false;

        this._onPointerMove = this._onPointerMove.bind(this);
        this._onPointerUp = this._onPointerUp.bind(this);
        this._onPointerCancel = this._onPointerCancel.bind(this);
        this._onKeyDown = this._onKeyDown.bind(this);
        this._onWindowBlur = this._onWindowBlur.bind(this);
        this._onVisibilityChange = this._onVisibilityChange.bind(this);
        this._onTouchMove = this._onTouchMove.bind(this);
        this._onTick = this._onTick.bind(this);
    }

    get _doc() {
        return browser.document || globalThis.document;
    }

    get _win() {
        return browser.window || globalThis;
    }

    startFromHandle(ev, meta) {
        if (this._destroyed || !ev || ev.isPrimary === false) {
            return;
        }
        const isTouch = ev.pointerType === "touch";
        if (!isTouch && ev.button !== 0) {
            return;
        }
        if (!meta?.deptId || !this.callbacks.canStart?.()) {
            return;
        }

        ev.stopPropagation();
        if (!isTouch && ev.cancelable) {
            ev.preventDefault();
        }

        this.cancel("restart");

        this._pending = {
            pointerId: ev.pointerId,
            pointerType: ev.pointerType || "mouse",
            startX: ev.clientX,
            startY: ev.clientY,
            lastX: ev.clientX,
            lastY: ev.clientY,
            meta,
            holdReady: !isTouch,
        };

        this._bindGlobalListeners(isTouch);
        if (isTouch) {
            this._holdTimer = browser.setTimeout(() => {
                this._holdTimer = null;
                if (this._pending && !this._destroyed) {
                    this._pending.holdReady = true;
                    this._activate();
                }
            }, TOUCH_HOLD_DELAY_MS);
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
        if (this.state.dragging && ev.cancelable) {
            ev.preventDefault();
        }
    }

    _onPointerMove(ev) {
        if (!this._pending && !this._active) {
            return;
        }
        const session = this._active || this._pending;
        if (
            session.pointerId !== undefined &&
            ev.pointerId !== undefined &&
            ev.pointerId !== session.pointerId
        ) {
            return;
        }
        session.lastX = ev.clientX;
        session.lastY = ev.clientY;

        if (!this._active) {
            const dist = Math.hypot(
                ev.clientX - session.startX,
                ev.clientY - session.startY
            );
            if (session.pointerType === "touch") {
                // Moving before hold threshold means the user wants to scroll, not drag.
                if (!session.holdReady && dist > TOUCH_SCROLL_ABORT_PX) {
                    this.cancel("touch-scroll");
                    return;
                }
                if (session.holdReady) {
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
        this._updatePosition();
    }

    _onPointerUp(ev) {
        if (!this._pending && !this._active) {
            return;
        }
        const session = this._active || this._pending;
        if (
            session.pointerId !== undefined &&
            ev.pointerId !== undefined &&
            ev.pointerId !== session.pointerId
        ) {
            return;
        }
        session.lastX = ev.clientX;
        session.lastY = ev.clientY;

        if (!this._active) {
            this.cancel("click");
            return;
        }

        this._updatePosition();
        const { meta, lastSlot, lastValid } = this._active;
        const tableEl = this.callbacks.getTableEl?.();
        const canDrop = Boolean(lastValid && lastSlot && !lastSlot.isNoOp);

        this._teardownActiveDom();
        const beforePositions = canDrop ? this._snapshotTbodyPositions(tableEl) : null;
        this._finishDragState();

        if (canDrop) {
            this.callbacks.onDrop?.({
                deptId: meta.deptId,
                beforeDeptId: lastSlot.beforeDeptId,
                afterDeptId: lastSlot.afterDeptId,
                beforePositions,
            });
        } else {
            this.callbacks.onCancel?.("invalid-or-noop");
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

    _resolveScrollContainer(rootEl, tableEl) {
        if (!rootEl) {
            return null;
        }
        const doc = this._doc;
        const isLocallyScrollable = (el) => {
            if (!el || el === doc?.body || el === doc?.documentElement) {
                return false;
            }
            if (el.scrollHeight <= el.clientHeight + 2) {
                return false;
            }
            const overflowY = browser.getComputedStyle?.(el)?.overflowY || "";
            return /(auto|scroll|overlay)/.test(overflowY);
        };
        if (isLocallyScrollable(rootEl)) {
            return rootEl;
        }
        let cursor = rootEl.parentElement;
        while (cursor && cursor !== doc?.body && cursor !== doc?.documentElement) {
            if (isLocallyScrollable(cursor)) {
                return cursor;
            }
            cursor = cursor.parentElement;
        }
        const fallback = closestScrollableY?.(tableEl || rootEl) || null;
        if (fallback && fallback !== doc?.documentElement && fallback !== doc?.body) {
            return fallback;
        }
        return rootEl;
    }

    _activate() {
        const pending = this._pending;
        if (!pending || this._destroyed || !this.callbacks.canStart?.()) {
            this.cancel("blocked");
            return;
        }
        const rootEl = this.callbacks.getRootEl?.();
        const tableEl = this.callbacks.getTableEl?.();
        const sourceTbody = tableEl?.querySelector(
            `tbody.o_tp_hr_dept_tbody[data-dept-id="${pending.meta.deptId}"]`
        );
        if (!rootEl || !tableEl || !sourceTbody) {
            this.cancel("missing-dom");
            return;
        }

        const doc = this._doc;
        const win = this._win;
        const scrollEl = this._resolveScrollContainer(rootEl, tableEl);
        const tempCollapsed = Boolean(sourceTbody.querySelector(".o_data_row"));

        doc?.body?.classList?.add("o_tp_hr_dept_dragging_body");
        tableEl.classList.add("o_tp_hr_dept_table_dragging");
        sourceTbody.classList.add("o_tp_hr_dept_source_dragging");
        if (tempCollapsed) {
            sourceTbody.classList.add("o_tp_hr_dept_temp_collapsed");
        }

        const previewEl = this._createPreviewPill(pending.meta);
        const dropLineEl = doc.createElement("div");
        dropLineEl.className = "o_tp_hr_dept_drop_line";
        dropLineEl.setAttribute("aria-hidden", "true");
        dropLineEl.style.display = "none";

        doc.body.append(previewEl, dropLineEl);

        this._active = {
            ...pending,
            rootEl,
            tableEl,
            scrollEl,
            sourceTbody,
            tempCollapsed,
            previewEl,
            dropLineEl,
            lastSlot: null,
            lastValid: false,
            highlightedTbody: null,
        };
        this._pending = null;
        this.state.dragging = true;
        this.state.draggingDeptId = pending.meta.deptId;
        this.callbacks.onDragStateChange?.(true);

        this._updatePosition();
        this._lastRafTs = win?.performance?.now?.() || Date.now();
        this._rafId = browser.requestAnimationFrame?.(this._onTick) || null;
    }

    _createPreviewPill(meta) {
        const doc = this._doc;
        const pill = doc.createElement("div");
        pill.className = "o_tp_hr_dept_drag_preview";
        pill.setAttribute("aria-hidden", "true");

        const icon = doc.createElement("i");
        icon.className = "oi o_tp_hr_dept_drag_preview_icon";
        icon.setAttribute("data-icon", "drag_indicator");
        icon.setAttribute("aria-hidden", "true");
        pill.appendChild(icon);

        const title = doc.createElement("span");
        title.className = "o_tp_hr_dept_drag_preview_name";
        title.textContent = String(meta.label || "");
        pill.appendChild(title);

        if (meta.isVirtual) {
            const vbadge = doc.createElement("span");
            vbadge.className = "o_tp_hr_virtual_badge";
            vbadge.textContent = "Phòng ảo";
            pill.appendChild(vbadge);
        }

        const count = doc.createElement("span");
        count.className = "o_tp_hr_dept_drag_preview_count";
        count.textContent = String(meta.countText || "");
        pill.appendChild(count);

        return pill;
    }

    _onTick(now) {
        if (!this._active || this._destroyed) {
            this._rafId = null;
            return;
        }
        const active = this._active;
        const ts = typeof now === "number" ? now : Date.now();
        const deltaMs = ts - (this._lastRafTs || ts);
        this._lastRafTs = ts;

        const scrollEl = active.scrollEl;
        if (scrollEl && scrollEl.scrollHeight > scrollEl.clientHeight + 2) {
            const { topEdge, bottomEdge } = this._getVerticalBounds(active);
            const deltaY = computeEdgeScrollDelta({
                pointerY: active.lastY,
                topEdge,
                bottomEdge,
                deltaMs,
            });
            if (deltaY) {
                const prevTop = scrollEl.scrollTop;
                const maxTop = Math.max(0, scrollEl.scrollHeight - scrollEl.clientHeight);
                const nextTop = Math.max(0, Math.min(maxTop, prevTop + deltaY));
                if (nextTop !== prevTop) {
                    scrollEl.scrollTop = nextTop;
                    this._updatePosition();
                }
            }
        }
        this._rafId = browser.requestAnimationFrame?.(this._onTick) || null;
    }

    _getVerticalBounds(active) {
        const scrollRect = (active.scrollEl || active.rootEl).getBoundingClientRect();
        const theadRect = active.tableEl.querySelector("thead")?.getBoundingClientRect();
        const topEdge = theadRect
            ? Math.max(scrollRect.top, theadRect.bottom)
            : scrollRect.top;
        return {
            scrollRect,
            topEdge,
            bottomEdge: scrollRect.bottom,
        };
    }

    _clearEdgeHighlight(active) {
        if (active.highlightedTbody) {
            active.highlightedTbody.classList.remove(
                "is-dept-drop-before",
                "is-dept-drop-after"
            );
            active.highlightedTbody = null;
        }
    }

    _updatePosition() {
        const active = this._active;
        if (!active) {
            return;
        }
        const doc = this._doc;
        const win = this._win;
        const vw = win?.innerWidth || 1280;
        const vh = win?.innerHeight || 800;

        // Keep pill centered horizontally near cursor and cleanly readable
        const pillRect = active.previewEl.getBoundingClientRect();
        const pillW = pillRect.width || 240;
        const pillH = pillRect.height || 40;
        const left = Math.max(8, Math.min(vw - pillW - 8, active.lastX + 14));
        const top = Math.max(8, Math.min(vh - pillH - 8, active.lastY - pillH / 2));
        active.previewEl.style.transform = `translate3d(${Math.round(left)}px, ${Math.round(top)}px, 0)`;

        const { scrollRect, topEdge, bottomEdge } = this._getVerticalBounds(active);
        const tableRect = active.tableEl.getBoundingClientRect();
        const boundRect = {
            left: Math.max(scrollRect.left, tableRect.left),
            right: Math.min(scrollRect.right, tableRect.right),
            top: Math.max(scrollRect.top, tableRect.top),
            bottom: Math.min(scrollRect.bottom, tableRect.bottom),
        };
        const pointerInside = isDepartmentDropPointerValid({
            pointerX: active.lastX,
            pointerY: active.lastY,
            containerRect: boundRect,
        });

        const tbodies = [
            ...active.tableEl.querySelectorAll(
                "tbody.o_tp_hr_dept_tbody[data-dept-draggable='1']"
            ),
        ];
        const targets = tbodies
            .map((tb) => {
                const rect = tb.getBoundingClientRect();
                return {
                    el: tb,
                    deptId: Number(tb.dataset.deptId || 0),
                    companyId: Number(tb.dataset.deptCompanyId || 0),
                    top: rect.top,
                    bottom: rect.bottom,
                };
            })
            .filter((t) => t.deptId > 0);

        const slot = pointerInside
            ? computeDepartmentDropSlot({
                  pointerY: active.lastY,
                  targets,
                  sourceDeptId: active.meta.deptId,
              })
            : null;

        let companyMismatch = false;
        if (slot && active.meta.companyId > 0) {
            for (const anchorId of [slot.beforeDeptId, slot.afterDeptId]) {
                if (!anchorId) {
                    continue;
                }
                const target = targets.find((t) => t.deptId === anchorId);
                if (target && target.companyId > 0 && target.companyId !== active.meta.companyId) {
                    companyMismatch = true;
                    break;
                }
            }
        }

        const valid = Boolean(pointerInside && slot && !companyMismatch);
        active.lastValid = valid;
        active.lastSlot = valid ? slot : null;

        doc?.body?.classList?.toggle("o_tp_hr_drop_forbidden_cursor", !valid);
        active.tableEl.classList.toggle("o_tp_hr_drop_invalid", !valid);
        this._clearEdgeHighlight(active);

        if (valid && slot && !slot.isNoOp && slot.lineY !== null) {
            const lineWidth = Math.max(120, Math.min(scrollRect.width, tableRect.width));
            const lineLeft = Math.max(scrollRect.left, tableRect.left);
            const clippedY = Math.max(topEdge, Math.min(bottomEdge - 2, slot.lineY));
            active.dropLineEl.style.display = "block";
            active.dropLineEl.style.left = `${Math.round(lineLeft)}px`;
            active.dropLineEl.style.top = `${Math.round(clippedY - 1)}px`;
            active.dropLineEl.style.width = `${Math.round(lineWidth)}px`;

            if (slot.targetEdge) {
                const edgeTarget = targets.find((t) => t.deptId === slot.targetEdge.deptId);
                if (edgeTarget?.el) {
                    edgeTarget.el.classList.add(
                        slot.targetEdge.edge === "before"
                            ? "is-dept-drop-before"
                            : "is-dept-drop-after"
                    );
                    active.highlightedTbody = edgeTarget.el;
                }
            }
        } else {
            active.dropLineEl.style.display = "none";
        }
    }

    _snapshotTbodyPositions(tableEl) {
        const map = new Map();
        if (!tableEl) {
            return map;
        }
        for (const tb of tableEl.querySelectorAll("tbody.o_tp_hr_dept_tbody")) {
            const deptId = Number(tb.dataset.deptId || 0);
            if (deptId > 0) {
                map.set(deptId, tb.getBoundingClientRect().top);
            }
        }
        return map;
    }

    _teardownActiveDom() {
        const doc = this._doc;
        if (this._holdTimer) {
            browser.clearTimeout?.(this._holdTimer);
            this._holdTimer = null;
        }
        if (this._rafId !== null) {
            browser.cancelAnimationFrame?.(this._rafId);
            this._rafId = null;
        }
        this._unbindGlobalListeners();

        doc?.body?.classList?.remove(
            "o_tp_hr_dept_dragging_body",
            "o_tp_hr_drop_forbidden_cursor"
        );
        const active = this._active;
        if (active) {
            this._clearEdgeHighlight(active);
            active.tableEl?.classList?.remove(
                "o_tp_hr_dept_table_dragging",
                "o_tp_hr_drop_invalid"
            );
            active.sourceTbody?.classList?.remove(
                "o_tp_hr_dept_source_dragging",
                "o_tp_hr_dept_temp_collapsed"
            );
            active.previewEl?.remove?.();
            active.dropLineEl?.remove?.();
        }
    }

    _finishDragState() {
        const wasDragging = this.state.dragging;
        this._pending = null;
        this._active = null;
        this.state.dragging = false;
        this.state.draggingDeptId = 0;
        if (wasDragging) {
            this.callbacks.onDragStateChange?.(false);
        }
    }

    cancel(reason = "cancel") {
        const wasActive = Boolean(this._active);
        this._teardownActiveDom();
        this._finishDragState();
        if (wasActive && reason !== "restart") {
            this.callbacks.onCancel?.(reason);
        }
    }

    destroy() {
        this._destroyed = true;
        this.cancel("destroy");
    }
}
