// Deterministic races against the shipped components and Odoo's actual bus methods.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require(process.env.TP_TYPESCRIPT_MODULE || '../../frontend/node_modules/typescript');
const root = process.env.TP_LIFECYCLE_SOURCE_ROOT || path.resolve(__dirname, '../..');
const read = p => fs.readFileSync(path.join(root, p), 'utf8');
const busSource = ts.createSourceFile('bus.js', read('addons/bus/static/src/services/bus_plugin.js'), ts.ScriptTarget.Latest, true);
const busClass = busSource.statements.find(n => ts.isClassDeclaration(n) && n.name.text === 'BusPlugin');
const busMethods = busClass.members.filter(n => ['subscribe', 'unsubscribe'].includes(n.name?.text)).map(n => n.getText(busSource));
const RealBus = new Function(`return class { ${busMethods.join('\n')} }`)();

class Target {
    constructor() { this.listeners = new Map(); }
    addEventListener(type, fn) { const s = this.listeners.get(type) || new Set(); s.add(fn); this.listeners.set(type, s); }
    removeEventListener(type, fn) { this.listeners.get(type)?.delete(fn); }
    dispatch(type, detail = {}) { for (const fn of [...(this.listeners.get(type) || [])]) fn({detail}); }
    count() { return [...this.listeners.values()].reduce((n, s) => n + s.size, 0); }
}
function fixture(file, name) {
    const hooks = {mount: [], unmount: [], destroy: [], start: []};
    const scope = {dead: false, isDestroyed() { return this.dead; }};
    const timers = new Map(); let timerId = 0;
    const document = new Target(), window = new Target();
    document.body = {classList: {add() {}, remove() {}}};
    document.visibilityState = 'visible';
    document.querySelector = () => null;
    const browser = Object.assign(window, {
        localStorage: {getItem: () => null, setItem() {}}, location: {pathname: '/'},
        setTimeout: fn => { timers.set(++timerId, fn); return timerId; },
        clearTimeout: id => timers.delete(id), setInterval: fn => {timers.set(++timerId, fn); return timerId;},
        clearInterval: id => timers.delete(id),
    });
    const bus = new RealBus(); bus.subscribeFnToWrapper = new Map(); bus.notificationBus = new Target();
    bus.start = () => Promise.resolve(); bus.addEventListener = window.addEventListener.bind(window); bus.removeEventListener = window.removeEventListener.bind(window);
    const calls = [];
    const orm = {call: async (...args) => { calls.push(args); if (scope.dead) throw new Error('service called after destroy'); return []; }};
    orm.silent = orm;
    const services = {orm, menu: {getAll:()=>[{xmlid:'tp_hr_workspace.menu_hr'}]}, bus_service: bus, notification: {add() {}}, action: {doAction: async () => {}}, dialog: {add() {}}, ui: {isSmall: false}};
    class Base {
        static components = {};
        setup() { this.orm = orm; this.model = {scale: 'week', load: async () => {calls.push(['model.load']); if(scope.dead) throw new Error('Component is destroyed');}}; this.uiService = services.ui; }
    }
    const type = new Proxy(() => type, {get: () => type});
    const date = {startOf() {return this;}, toISODate: () => '2026-12-10'};
    const signal = Object.assign(() => {}, {ref: () => ({})});
    const stubs = {
        Component: Base, ConnectionLostError: class extends Error {}, AttendeeCalendarController: Base, AttendeeCalendarCommonRenderer: Base,
        AttendeeCalendarRenderer: Base, CalendarCommonRenderer: Base, CalendarCommonPopover: Base,
        calendarCommonRendererProps: {}, attendeeCalendarView: {Model: Base},
        proxy: v => v, computed: fn=>fn, signal, t: type, useProps: () => ({}), useScope: () => scope,
        onMounted: f => hooks.mount.push(f), onWillUnmount: f => hooks.unmount.push(f),
        onWillDestroy: f => hooks.destroy.push(f), onWillStart: f => hooks.start.push(f), onWillUpdateProps() {},
        useListener(target, type, fn) { target.addEventListener(type, fn); hooks.destroy.push(() => target.removeEventListener(type, fn)); },
        useBus(target, type, fn) {target.addEventListener(type, fn); hooks.unmount.push(() => target.removeEventListener(type, fn));},
        useService: name => services[name], usePlugin: () => ({size: () => 2}), useSetupAction() {},
        useAskRecurrenceUpdatePolicy: () => async () => 'self_only',
        registry: {category: () => ({add() {}})}, browser, router: {current: {}}, routerBus: new Target(),
        saveError: e => ({message: e.message}), isFeatureReleased: () => true, uuid: () => 'test-token',
    };
    const exports = {};
    const source = ts.transpileModule(read(file), {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022}}).outputText;
    vm.runInNewContext(source, {exports, require: () => stubs, luxon: {DateTime: {local: () => date}},
        document, window, console, setTimeout: browser.setTimeout, clearTimeout: browser.clearTimeout,
        URLSearchParams, Date, Promise, FileReader: class {}}, {filename: file});
    const component = new exports[name](); component.env = {services}; component.props = {};
    component.setup();
    return {component, bus, calls, scope, hooks, timers, services, browser, document, window,
        mount() {component.scrollToNow = () => {}; for (const f of hooks.mount) f();},
        destroy(mounted = true) {if(mounted) for(const f of hooks.unmount) f(); for(const f of hooks.destroy) f(); scope.dead = true;},
        async flush() {const pending = [...timers.values()]; timers.clear(); for(const fn of pending) await fn();},
    };
}
const personal = 'custom_addons/tp_personal_tools/static/src/';
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
for (const [file, cls, topics] of [
    ['calendar/personal_calendar_view.js', 'TpPersonalCalendarController', ['tp_personal_tools/calendar_updated','tp_personal_tools/room_booking_updated']],
    ['room_booking/room_booking.js', 'TpRoomBookingBoard', ['tp_personal_tools/room_booking_updated','tp_personal_tools/calendar_updated']],
]) {
    test(`${cls}: notifications after teardown`, async () => {
        const f = fixture(personal + file, cls); f.mount();
        assert.equal(f.bus.notificationBus.count(), 2);
        f.destroy();
        for(const topic of topics) f.bus.notificationBus.dispatch(topic, {payload:{}});
        assert.equal(f.bus.notificationBus.count(), 0, 'every registered bus listener must be removed');
        await f.flush(); assert.equal(f.calls.length, 0);
    });
}
for(const [file,cls] of [
    ['custom_addons/tp_hr_workspace/static/src/overview/overview.js','HrOverview'],
    ['custom_addons/tp_web_home/static/src/navigation/nav_page.js','TpNavPage'],
]) test(`${cls}: every bus callback is removed`,async()=>{
    const f=fixture(file,cls);f.component.props={action:{params:{group:'hr_admin'}}};f.mount();
    assert.ok(f.bus.notificationBus.count()>=2);f.destroy();assert.equal(f.bus.notificationBus.count(),0);
});
test('home removes all bus and reconnect callbacks',async()=>{
    const f=fixture(personal+'calendar/personal_calendar_view.js','TpPersonalCalendarController');
    const ast=ts.createSourceFile('home.js',read('custom_addons/tp_web_home/static/src/home/home_launcher.js'),ts.ScriptTarget.Latest,true);
    const cls=ast.statements.find(n=>ts.isClassDeclaration(n)&&n.name.text==='HomeLauncher');
    const method=cls.members.find(n=>n.name?.text==='_attachRealtimeBus').getText(ast);
    const home=new Function('browser','document','window',`return {${method}}`)(f.browser,f.document,f.window);
    home.env={services:f.services};home.destroyed=false;
    const initial=f.window.count();home._attachRealtimeBus();home._unsubscribeBus();
    assert.equal(f.bus.notificationBus.count(),0);assert.equal(f.window.count(),initial);
});
test('request badge reconnect reloads counts and teardown drops late answers',async()=>{
    const f=fixture(personal+'calendar/personal_calendar_view.js','TpPersonalCalendarController');
    const exports={},source=ts.transpileModule(read('custom_addons/tp_request/static/src/realtime/request_live.js'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
    const stubs={proxy:v=>v,browser:f.browser,registry:{category:()=>({add(){}})}};
    vm.runInNewContext(source,{exports,require:()=>stubs,document:f.document,window:f.window,navigator:{onLine:true}});
    let count=1,calls=0;
    const orm={silent:{call:async()=>{calls++;return {to_approve:count};}}};
    const initial=f.window.count();
    const service=exports.tpRequestLiveService.start({bus:new Target()},{orm,bus_service:f.bus});
    await service.refreshNow();assert.equal(service.state.sidebar.to_approve,1);
    count=7;const before=calls;f.window.dispatch('BUS:RECONNECT');await new Promise(setImmediate);
    assert.ok(calls>before);assert.equal(service.state.sidebar.to_approve,7);
    let finish;orm.silent.call=()=>new Promise(r=>finish=r);
    const pending=service.refreshSidebar();service.destroy();finish({to_approve:99});await pending;
    assert.equal(service.state.sidebar.to_approve,7);assert.equal(f.window.count(),initial);assert.equal(f.bus.notificationBus.count(),0);
});
test('booking refresh cannot continue to a second RPC after destroy', async () => {
    const f = fixture(personal+'room_booking/room_booking.js', 'TpRoomBookingBoard');
    let resolve; f.component.loadBoard = () => new Promise(r => resolve = r);
    f.component.state.view = 'mine';
    const pending = f.component.refresh(); f.destroy(false); resolve(); await pending;
    assert.equal(f.calls.length, 0);
});
test('dialog does not reload a closed parent', async () => {
    const f = fixture(personal+'calendar/personal_calendar_view.js', 'TpPersonalCalendarController');
    let props; f.component.displayDialog = (_type, p) => props = p;
    f.component.openEventDialog(1); f.destroy(false);
    await props.onSaved(); await props.onDeleted(); assert.equal(f.calls.length, 0);
});
test('picker ignores response and finally after destroy before mount', async () => {
    const f = fixture(personal+'shared/colleague_picker.js', 'TpColleaguePicker');
    let resolve; f.component.orm.call = () => new Promise(r => resolve = r);
    const pending = f.component.fetchColleagues('abc'); f.destroy(false);
    const snapshot = JSON.stringify(f.component.state); resolve([{user_id:1}]); await pending;
    assert.equal(JSON.stringify(f.component.state), snapshot);
});
test('picker keeps newest response, including during debounce', async () => {
    const f = fixture(personal+'shared/colleague_picker.js', 'TpColleaguePicker');
    const resolves = []; f.component.orm.call = () => new Promise(r => resolves.push(r));
    const first = f.component.fetchColleagues('a');
    f.component.onInput({target:{value:'ab'}}); resolves[0]([{name:'stale'}]); await first;
    assert.deepEqual(Array.from(f.component.state.results), []);
    const work = f.flush(); resolves[1]([{name:'new'}]); await work; await Promise.resolve();
    assert.equal(f.component.state.results[0].name, 'new');
});
test('dialog availability keeps newest response', async () => {
    const f = fixture(personal+'calendar/calendar_event_dialog.js', 'TpCalendarEventDialog');
    const resolves = []; f.component.orm.call = () => new Promise(r => resolves.push(r));
    const old = f.component.refreshConflicts(); const latest = f.component.refreshConflicts();
    resolves[2]([{id:'new'}]); resolves[3]([{id:2}]); await latest;
    resolves[0]([{id:'old'}]); resolves[1]([{id:1}]); await old;
    assert.equal(f.component.state.conflicts[0].id, 'new');
});
test('active picker reports real RPC errors', async () => {
    const f = fixture(personal+'shared/colleague_picker.js', 'TpColleaguePicker');
    f.component.orm.call = async () => {throw new Error('network failed');};
    await f.component.fetchColleagues('a'); assert.ok(f.component.state.error, 'failure must remain visible');
});
test('availability response during debounce cannot validate the previous slot', async () => {
    const f = fixture(personal+'room_booking/room_booking.js', 'TpRoomBookingBoard');
    f.component.state.formOpen = true;
    Object.assign(f.component.state.form,{roomId:1,date:'2026-12-10',startTime:'10:00',duration:60});
    let resolve; f.component.orm.call = () => new Promise(r => resolve = r);
    const pending = f.component.runCheck();
    f.component.state.form.startTime='11:00'; f.component._formChanged();
    resolve({available:true,marker:'old'}); await pending;
    assert.equal(f.component.state.check,null);
});
test('late roster cannot replace a newer participant selection', async () => {
    const f = fixture(personal+'shared/meeting_participant_picker.js','TpMeetingParticipantPicker');
    const resolves=[]; f.component.orm.call=()=>new Promise(r=>resolves.push(r));
    const old=f.component.openRosterModal(); const latest=f.component._refreshPreview();
    resolves[1]({digest:'new',roster:[]});await latest;
    resolves[0]({digest:'old',roster:[]});await old;
    assert.equal(f.component.state.summary.digest,'new');
});
test('closing roster preserves the pending selection notification',async()=>{
    const f=fixture(personal+'shared/meeting_participant_picker.js','TpMeetingParticipantPicker');
    const resolves=[];let notified=0;
    f.component.props.onChange=()=>notified++;
    f.component.orm.call=()=>new Promise(r=>resolves.push(r));
    const preview=f.component._refreshPreview();
    const roster=f.component.openRosterModal();
    f.component.closeRosterModal();
    resolves[0]({digest:'current'});await preview;
    resolves[1]({digest:'current',roster:[]});await roster;
    assert.equal(notified,1);
});
(async () => {
    let failed = 0;
    for(const [name, fn] of tests) {try {await fn(); console.log('PASS', name);} catch(e) {failed++; console.log('FAIL', name, e.message);}}
    console.log(JSON.stringify({tests: tests.length, failed})); process.exitCode = failed ? 1 : 0;
})();
