const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const base = path.join(__dirname, '../../custom_addons/tp_hr_workspace/static/src/table/');
const listeners = {};
const bodyClassList = new Set();
const makeClassList = (initial = []) => {
    const set = new Set(initial);
    return {
        add: (...cls) => cls.forEach((c) => set.add(c)),
        remove: (...cls) => cls.forEach((c) => set.delete(c)),
        toggle: (c, force) => (force === undefined ? (set.has(c) ? set.delete(c) : set.add(c)) : (force ? set.add(c) : set.delete(c))),
        contains: (c) => set.has(c),
        _set: set,
    };
};

const context = {
    Component: class {},
    RelationalModel: class {},
    ListController: class {},
    ListRenderer: class {
        setup() {}
        getGroupConfigMenuProps(group) {
            return { configItems: [['edit_group', { label: 'Edit', isVisible: false }]], group };
        }
        onGroupHeaderClicked() { context.baseHeaderClicks++; }
    },
    listView: {},
    TpTableFilterBar: class {},
    HrEmployeeFilterBar: class {},
    InlineErrors: class {},
    Dialog: class {},
    user: { activeCompany: { id: 1 } },
    browser: {
        document: null,
        window: null,
        setTimeout: (fn) => 1,
        clearTimeout: () => {},
        requestAnimationFrame: () => 1,
        cancelAnimationFrame: () => {},
        getComputedStyle: () => ({ overflowY: 'auto', transform: 'none' }),
        matchMedia: () => ({ matches: false }),
    },
    closestScrollableY: () => null,
    registry: { category: () => ({ add() {} }) },
    rpcBus: { trigger: () => {} },
    render() { context.renders++; },
    session: {},
    onWillUnmount() {},
    onPatched() {},
    useSortable: (options) => { context.sortable = options; return { dragging: false }; },
    queueMicrotask: (fn) => fn(),
    baseHeaderClicks: 0,
    renders: 0,
    saveError: (err, { verb, note }) => ({
        kind: /Denied|Access/.test(err.message) ? 'access' : 'connection',
        title: `Lỗi ${verb}`,
        message: err.message,
        note,
    }),
};

context.browser.window = {
    innerWidth: 1440,
    innerHeight: 900,
    performance: { now: () => 100 },
    addEventListener: (name, fn) => { listeners[name] = fn; },
    removeEventListener: (name) => { delete listeners[name]; },
};
context.browser.document = {
    visibilityState: 'visible',
    body: {
        classList: makeClassList(),
        append: (...els) => els.forEach((el) => context.appended.push(el)),
    },
    createElement: (tag) => ({
        tagName: tag.toUpperCase(),
        className: '',
        style: {},
        textContent: '',
        children: [],
        attributes: {},
        setAttribute(k, v) { this.attributes[k] = v; },
        appendChild(child) { this.children.push(child); },
        getBoundingClientRect: () => ({ width: 220, height: 38 }),
        remove() { this.removed = true; },
    }),
    addEventListener: (name, fn) => { listeners[`doc:${name}`] = fn; },
    removeEventListener: (name) => { delete listeners[`doc:${name}`]; },
};
context.appended = [];

vm.createContext(context);
for (const file of [
    'employee_reorder_rules.js',
    'department_reorder_rules.js',
    'department_reorder_drag.js',
    'table.js',
]) {
    const code = fs.readFileSync(base + file, 'utf8')
        .replace(/^import [\s\S]*?;\r?\n/gm, '')
        .replace(/export /g, '');
    vm.runInContext(code, context);
}
vm.runInContext(
    'globalThis.analyzeDept = analyzeDepartmentReorderState;\n' +
    'globalThis.computeSlot = computeDepartmentDropSlot;\n' +
    'globalThis.computeStep = computeStepAnchors;\n' +
    'globalThis.computeScroll = computeEdgeScrollDelta;\n' +
    'globalThis.DragCtrl = DepartmentDragController;\n' +
    'globalThis.Renderer = HrListRenderer;\n' +
    'globalThis.Controller = HrListController;',
    context,
);

const baseState = {
    resModel: 'hr.employee',
    isGrouped: true,
    groupBy: ['department_id'],
    orderBy: [{ name: 'sequence', asc: true }, { name: 'id', asc: true }],
    domain: [['active', '=', true]],
    context: {},
    canReorderDepartmentsSession: true,
    canEditView: true,
    draggableGroupCount: 3,
};

assert.equal(context.analyzeDept(baseState).canDrag, true);
assert.equal(context.analyzeDept({ ...baseState, draggableGroupCount: 1 }).canDrag, false);
assert.equal(context.analyzeDept({ ...baseState, draggableGroupCount: 1 }).showLockBanner, false);
assert.equal(context.analyzeDept({ ...baseState, domain: [['tp_department_kind', '=', 'virtual']] }).canDrag, true);
assert.equal(context.analyzeDept({ ...baseState, domain: [['name', 'ilike', 'An']] }).canDrag, false);
assert.equal(context.analyzeDept({ ...baseState, domain: [['name', 'ilike', 'An']] }).showLockBanner, true);
assert.equal(context.analyzeDept({ ...baseState, orderBy: [{ name: 'name', asc: true }] }).canDrag, false);
assert.equal(context.analyzeDept({ ...baseState, canReorderDepartmentsSession: false }).showHandles, false);

// Slot & step computation
const targets = [
    { deptId: 10, top: 100, bottom: 200 },
    { deptId: 20, top: 200, bottom: 300 },
    { deptId: 30, top: 300, bottom: 400 },
];
assert.equal(context.computeSlot({ pointerY: 220, targets, sourceDeptId: 10 }).isNoOp, true);
const move10After20 = context.computeSlot({ pointerY: 270, targets, sourceDeptId: 10 });
assert.equal(move10After20.isNoOp, false);
assert.equal(move10After20.afterDeptId, 20);
assert.equal(move10After20.beforeDeptId, 30);

assert.deepEqual({ ...context.computeStep([10, 20, 30], 20, -1) }, { beforeId: 10, afterId: null, targetIndex: 0, total: 3 });
assert.deepEqual({ ...context.computeStep([10, 20, 30], 20, 1) }, { beforeId: null, afterId: 30, targetIndex: 2, total: 3 });
assert.equal(context.computeStep([10, 20, 30], 10, -1), null);
assert.equal(context.computeStep([10, 20, 30], 30, 1), null);

// Edge scroll delta increases smoothly near edges and caps cleanly
const nearBottom = context.computeScroll({ pointerY: 480, topEdge: 100, bottomEdge: 500, threshold: 64, maxSpeed: 16, deltaMs: 16 });
const closerBottom = context.computeScroll({ pointerY: 498, topEdge: 100, bottomEdge: 500, threshold: 64, maxSpeed: 16, deltaMs: 16 });
assert.ok(nearBottom > 0 && closerBottom > nearBottom && closerBottom <= 16);
assert.equal(context.computeScroll({ pointerY: 300, topEdge: 100, bottomEdge: 500, threshold: 64, maxSpeed: 16, deltaMs: 16 }), 0);

(async () => {
    context.session.tp_hr_can_reorder_departments = true;
    context.session.tp_hr_can_reorder = true;

    const makeRenderer = () => {
        const r = Object.create(context.Renderer.prototype);
        const groups = [
            { id: 'g1', value: [10, 'Phòng A'], displayName: 'Phòng A', groupByField: { name: 'department_id' }, isFolded: false, list: { records: [{ resId: 101, selected: true }] } },
            { id: 'g2', value: [20, 'Ban Giám đốc'], displayName: 'Ban Giám đốc', groupByField: { name: 'department_id' }, isFolded: true, list: { records: [] } },
            { id: 'g3', value: [30, 'Phòng Ảo'], displayName: 'Phòng Ảo', groupByField: { name: 'department_id' }, isFolded: false, list: { records: [{ resId: 301, selected: false }] } },
            { id: 'g0', value: false, displayName: false, groupByField: { name: 'department_id' }, isFolded: true, list: { records: [] } },
        ];
        let reloadCount = 0;
        const notices = [];
        const scrollBox = {
            scrollTop: 140,
            scrollLeft: 0,
            scrollHeight: 900,
            clientHeight: 400,
            getBoundingClientRect: () => ({ left: 0, right: 800, top: 80, bottom: 480 }),
        };
        r.props = {
            list: {
                resModel: 'hr.employee',
                isGrouped: true,
                groupBy: ['department_id'],
                orderBy: [{ name: 'sequence', asc: true }],
                domain: [],
                context: { allowed_company_ids: [1] },
                groups,
                selection: [{ resId: 101 }],
                model: { root: { load: async () => { reloadCount++; } } },
            },
            activeActions: { edit: true },
        };
        r.env = { config: {} };
        r.rootRef = () => scrollBox;
        r.tableRef = () => ({ querySelectorAll: () => [], querySelector: () => null });
        r.notificationService = { add: (...args) => notices.push(args) };
        r.setup();
        return { r, groups, scrollBox, notices, getReloadCount: () => reloadCount };
    };

    // 1. Optimistic move + success preserves fold, selection, scroll, and unassigned group at end
    const s1 = makeRenderer();
    const rpcCalls = [];
    s1.r.orm = {
        call: async (model, method, args) => {
            rpcCalls.push([model, method, args]);
            if (method === 'tp_get_department_order_meta') {
                return { can_reorder: true, company_id: 1, order_version: 'v1', virtual_ids: [30], company_by_id: { '10': 1, '20': 1, '30': 1 } };
            }
            return { ok: true, conflict: false, changed: true, ordered_ids: [20, 10, 30], order_version: 'v2' };
        },
    };
    await s1.r.syncDepartmentOrderMeta(true);
    await s1.r.onDepartmentGroupDrop({ deptId: 20, beforeDeptId: 10 });
    assert.deepEqual([...s1.groups].map((g) => s1.r.hrGroupDeptId(g)), [20, 10, 30, 0]);
    assert.equal(s1.groups[0].isFolded, true);
    assert.equal(s1.groups[1].list.records[0].selected, true);
    assert.equal(s1.scrollBox.scrollTop, 140);
    assert.equal(s1.notices.at(-1)[0], 'Đã cập nhật thứ tự phòng ban');
    assert.equal(s1.getReloadCount(), 0);

    // 2. Concurrent conflict restores + reloads canonical order
    const s2 = makeRenderer();
    s2.r._tpDeptOrderVersion = 'v1';
    s2.r.orm = {
        call: async () => ({
            ok: false,
            conflict: true,
            order_version: 'v9',
            ordered_ids: [30, 20, 10],
            message: 'Thứ tự phòng ban vừa được người khác cập nhật.',
        }),
    };
    await s2.r.onDepartmentGroupDrop({ deptId: 20, beforeDeptId: 10 });
    assert.equal(s2.getReloadCount(), 1);
    assert.equal(s2.r._tpDeptOrderVersion, 'v9');
    assert.equal(s2.r.tpReorderError.kind, 'business');

    // 3. Failure rollback keeps original order, scroll, fold, and sets retry payload
    const s3 = makeRenderer();
    s3.r.orm = { call: async () => { throw new Error('Network lost'); } };
    await s3.r.onDepartmentGroupDrop({ deptId: 30, beforeDeptId: 10 });
    assert.deepEqual([...s3.groups].map((g) => s3.r.hrGroupDeptId(g)), [10, 20, 30, 0]);
    assert.equal(s3.scrollBox.scrollTop, 140);
    assert.deepEqual({ ...s3.r._tpLastFailedDeptMove }, { deptId: 30, beforeDeptId: 10, afterDeptId: null });
    assert.equal(s3.r.tpReorderError.note, 'Đã khôi phục vị trí cũ trong danh sách.');

    // Retry succeeds
    s3.r.orm = { call: async () => ({ ok: true, changed: true, ordered_ids: [30, 10, 20], order_version: 'v3' }) };
    await s3.r.retryLastDepartmentReorder();
    assert.deepEqual([...s3.groups].map((g) => s3.r.hrGroupDeptId(g)), [30, 10, 20, 0]);
    assert.equal(s3.r._tpLastFailedDeptMove, null);

    // 4. GroupConfigMenu only attaches move items for draggable departments (never deptId=0)
    const menuReal = s1.r.getGroupConfigMenuProps(s1.groups[0]);
    assert.ok(menuReal.configItems.some(([k]) => k === 'tp_move_dept_up'));
    assert.ok(menuReal.configItems.some(([k]) => k === 'tp_move_dept_down'));
    const menuNone = s1.r.getGroupConfigMenuProps(s1.groups[3]);
    assert.equal(menuNone.configItems.some(([k]) => k.startsWith('tp_move_dept')), false);

    // 5. DepartmentDragController lifecycle: Escape cancels cleanly and restores DOM classes
    let dropCalled = 0;
    let cancelCalled = 0;
    const tbClass = makeClassList(['o_tp_hr_dept_tbody']);
    const tableClass = makeClassList();
    const fakeTbody = {
        dataset: { deptId: '10', deptDraggable: '1', deptCompanyId: '1' },
        classList: tbClass,
        querySelector: () => ({ tagName: 'TR' }),
        getBoundingClientRect: () => ({ top: 100, bottom: 200 }),
    };
    const fakeTable = {
        classList: tableClass,
        querySelector: (sel) => (sel.includes('10') ? fakeTbody : null),
        querySelectorAll: () => [
            fakeTbody,
            { dataset: { deptId: '20', deptDraggable: '1', deptCompanyId: '1' }, classList: makeClassList(), getBoundingClientRect: () => ({ top: 200, bottom: 300 }) },
        ],
        getBoundingClientRect: () => ({ left: 0, right: 800, top: 80, bottom: 480 }),
    };
    const ctrl = new context.DragCtrl({
        getRootEl: () => s1.scrollBox,
        getTableEl: () => fakeTable,
        canStart: () => true,
        onDrop: () => { dropCalled++; },
        onCancel: () => { cancelCalled++; },
    });
    ctrl.startFromHandle(
        { isPrimary: true, pointerType: 'mouse', button: 0, pointerId: 1, clientX: 50, clientY: 120, cancelable: true, preventDefault() {}, stopPropagation() {} },
        { deptId: 10, label: 'Phòng A', countText: '1 thành viên', isVirtual: false, companyId: 1 },
    );
    listeners.pointermove({ pointerId: 1, clientX: 55, clientY: 145, cancelable: true, preventDefault() {} });
    assert.equal(ctrl.state.dragging, true);
    assert.equal(tbClass.contains('o_tp_hr_dept_temp_collapsed'), true);
    assert.equal(context.browser.document.body.classList.contains('o_tp_hr_dept_dragging_body'), true);
    listeners.keydown({ key: 'Escape', cancelable: true, preventDefault() {}, stopPropagation() {} });
    assert.equal(ctrl.state.dragging, false);
    assert.equal(tbClass.contains('o_tp_hr_dept_temp_collapsed'), false);
    assert.equal(context.browser.document.body.classList.contains('o_tp_hr_dept_dragging_body'), false);
    assert.equal(dropCalled, 0);
    assert.equal(cancelCalled, 1);

    // 6. Whole cyan header bar initiates desktop drag while skipping interactive controls, touch, and deptId=0
    const headerStarted = [];
    s1.r.tpDeptDrag = { startFromHandle: (ev, meta) => headerStarted.push({ ev, meta }) };
    const mkEvt = (overrides = {}) => ({
        isPrimary: true,
        pointerType: 'mouse',
        button: 0,
        clientX: 180,
        clientY: 120,
        target: { closest: () => null },
        ...overrides,
    });
    s1.r.onDeptHeaderPointerDown(mkEvt(), s1.groups[0]);
    assert.equal(headerStarted.length, 1);
    assert.equal(headerStarted[0].meta.deptId, 20);
    s1.r.onDeptHeaderPointerDown(mkEvt({ target: { closest: (sel) => (sel.includes('.o_group_config') ? {} : null) } }), s1.groups[0]);
    assert.equal(headerStarted.length, 1);
    s1.r.onDeptHeaderPointerDown(mkEvt({ pointerType: 'touch' }), s1.groups[0]);
    assert.equal(headerStarted.length, 1);
    s1.r.onDeptHeaderPointerDown(mkEvt(), s1.groups[3]);
    assert.equal(headerStarted.length, 1);

    console.log('PASS HR department order: rules, slot/step, optimistic/conflict/rollback, menu, drag lifecycle');
})().catch((err) => {
    console.error(err);
    process.exitCode = 1;
});
