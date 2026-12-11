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
    const hooks = {mount: [], unmount: [], destroy: [], start: [], update: []};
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
    Object.defineProperty(orm, 'silent', {get() {return this;}});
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
        onWillDestroy: f => hooks.destroy.push(f), onWillStart: f => hooks.start.push(f), onWillUpdateProps: f => hooks.update.push(f),
        useListener(target, type, fn) { target.addEventListener(type, fn); hooks.destroy.push(() => target.removeEventListener(type, fn)); },
        useBus(target, type, fn) {target.addEventListener(type, fn); hooks.unmount.push(() => target.removeEventListener(type, fn));},
        useService: name => services[name], usePlugin: () => ({size: () => 2}), useSetupAction() {},
        useAskRecurrenceUpdatePolicy: () => async () => 'self_only',
        registry: {category: () => ({add() {}})}, browser, router: {current: {}}, routerBus: new Target(),
        saveError: e => ({message: e.message}), isFeatureReleased: () => true, uuid: () => 'test-token',
    };
    const exports = {};
    const helperFile = 'custom_addons/tp_personal_tools/static/src/shared/rpc_timeout.js';
    if (fs.existsSync(path.join(root, helperFile))) {
        const helperExports = {};
        vm.runInNewContext(ts.transpileModule(read(helperFile), {compilerOptions: {module:ts.ModuleKind.CommonJS}}).outputText,
            {exports:helperExports,require:()=>stubs,Event}, {filename:helperFile});
        Object.assign(stubs,helperExports);
    }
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
test('view timeout settles real core RPC and retains the scoped method guard', async()=>{
    const requests=[];
    class XHR extends EventTarget {
        constructor(){super();this.timeout=0;requests.push(this);}
        open(){} setRequestHeader(){} send(){} abort(){}
    }
    class Bus extends Target {trigger(type,detail){this.dispatch(type,detail);}}
    const rpcExports={};
    vm.runInNewContext(ts.transpileModule(read('addons/web/static/src/core/network/rpc.js'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,
        {exports:rpcExports,require:()=>({EventBus:Bus,browser:{XMLHttpRequest:XHR}}),Event});
    const helper={};
    vm.runInNewContext(ts.transpileModule(read(personal+'shared/rpc_timeout.js'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,
        {exports:helper,require:()=>({browser:{XMLHttpRequest:XHR}}),Event});
    const hooksSource=ts.createSourceFile('hooks.js',read('addons/web/static/src/core/utils/hooks.js'),ts.ScriptTarget.Latest,true);
    const protectSource=hooksSource.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='protectMethod').getText(hooksSource);
    const protect=new Function('useService','handleAbortError',`return (${protectSource})`)(
        {handleCallWhenDestroyed:()=>Promise.reject(new Error('Component is destroyed'))},error=>{throw error;});
    const scope={status:1,run:fn=>Promise.resolve(fn())};
    const service={rpc:rpcExports.rpc};
    service.call=protect(scope,function(){return this.rpc('/qa',{}, {silent:true,cache:false});});
    const scoped=helper.withRpcTimeout(service);
    const pending=scoped.call();assert.equal(requests[0].timeout,20000);
    requests[0].dispatchEvent(new Event('timeout'));
    await assert.rejects(pending,e=>e instanceof rpcExports.ConnectionLostError);
    const success=scoped.call();requests[1].status=200;requests[1].response=JSON.stringify({result:7});requests[1].dispatchEvent(new Event('load'));assert.equal(await success,7);
    scope.status=2;await assert.rejects(scoped.call(),/Component is destroyed/);
    assert.equal(requests.length,2,'destroy guard must run before creating any new request');
});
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
for (const order of [[0, 1], [1, 0]]) test(`calendar reload superseded by a live reload still settles (responses ${order.join('→')})`, async () => {
    // Real core KeepLast: a superseded task never settles, which left the save dialog busy.
    const concurrency = {};
    vm.runInNewContext(ts.transpileModule(read('addons/web/static/src/core/utils/concurrency.js'), {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022}}).outputText,
        {exports: concurrency, require: () => ({}), setTimeout, clearTimeout, Promise});
    const f = fixture(personal+'calendar/personal_calendar_view.js', 'TpPersonalCalendarModel');
    const keepLast = new concurrency.KeepLast(), fetches = [];
    Object.getPrototypeOf(Object.getPrototypeOf(f.component)).load = function () {
        return keepLast.add(new Promise((resolve, reject) => fetches.push({resolve, reject})));
    };
    let saved = false;
    const saveReload = f.component.load().then(() => { saved = true; });
    const liveReload = f.component.load();
    for (const i of order) fetches[i].resolve();
    await liveReload;
    await Promise.race([saveReload, new Promise(r => setTimeout(r, 50))]);
    assert.equal(saved, true, 'the save reload must settle once the newer load settles');
    const older = f.component.load(), newer = f.component.load();
    fetches[3].reject(new Error('newer failed')); fetches[2].resolve();
    await assert.rejects(newer, /newer failed/);
    await older;
    assert.equal(f.component.tpLoadWaiters.size, 0);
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
test('late booking save cannot close or clear busy in a newer form session', async () => {
    const f = fixture(personal+'room_booking/room_booking.js', 'TpRoomBookingBoard');
    f.component.fieldErrors = () => [];
    f.component._ensureAlarms = () => {};
    f.component.loadBoard = async () => {};
    f.component.state.form.title = 'Old request';
    let resolve;
    f.component.orm.call = () => new Promise(r => {resolve=r;});
    const pending = f.component.submit();
    f.component._openForm({...f.component.state.form, title:'New session'});
    f.component.state.busy = true; // a newer operation owns busy now
    resolve({ok:true, summary:{room_name:'Old room'}});
    await pending;
    assert.equal(f.component.state.formOpen, true);
    assert.equal(f.component.state.form.title, 'New session');
    assert.equal(f.component.state.busy, true);
});

test('booking failure preserves the operation token for an explicit retry', async () => {
    const f = fixture(personal+'room_booking/room_booking.js', 'TpRoomBookingBoard');
    f.component.fieldErrors = () => [];
    f.component.state.form.title = 'Unknown previous outcome';
    f.component._pendingToken = 'previous-attempt';
    const tokens=[];
    f.component.orm.call = async (...args) => {tokens.push(args[2][1]);throw new Error('Payload already saved');};
    await f.component.submit();await f.component.submit();
    assert.deepEqual(tokens,['previous-attempt','previous-attempt']);
    assert.equal(f.component.state.form.title,'Unknown previous outcome');
    assert.equal(f.component.state.busy,false);
});

test('late room save cannot reopen the closed directory', async () => {
    const f = fixture(personal+'room_booking/room_booking.js', 'TpRoomBookingBoard');
    f.component.editRoom({id:1,name:'Room',code:'QA',capacity:6,active:true});
    let resolve;
    f.component.orm.call = () => new Promise(r => {resolve=r;});
    let reads=0;f.component.orm.searchRead=async()=>{reads++;return[];};
    const pending=f.component.saveRoom();f.component.closeRooms();resolve({id:1});await pending;
    assert.equal(f.component.state.rooms.open,false);
    assert.equal(reads,0,'closed directory must not start another request');
});

test('changing a validated slot clears availability before debounce', () => {
    const f = fixture(personal+'room_booking/room_booking.js', 'TpRoomBookingBoard');
    f.component.state.check = {available:true, summary:{room_name:'Previous room'}};
    f.component.state.form.roomId = 2;
    f.component._formChanged();
    assert.equal(f.component.state.check, null, 'previous room must not remain available while waiting for debounce');
});
test('a slot network failure is visible and never reported as available', async () => {
    const f=fixture(personal+'room_booking/room_booking.js','TpRoomBookingBoard');
    f.component.state.formOpen=true;
    Object.assign(f.component.state.form,{roomId:1,date:'2026-12-16',startTime:'11:00',duration:60});
    f.component.orm.call=async()=>{const error=new Error('Connection lost');error.name='ConnectionLostError';throw error;};
    await f.component.runCheck();
    assert(f.component.state.check?.error,'the form must explain why availability is unknown');
    assert.notEqual(f.component.state.check.available,true);
    assert.equal(f.component.state.checking,false);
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
test('late room options cannot start a preview for the previous room', async()=>{
    const f=fixture(personal+'shared/meeting_participant_picker.js','TpMeetingParticipantPicker');
    f.component.props.roomId=1;f.component.state.selection.employee_ids=[42];
    const resolves=[],previews=[];
    f.component.orm.call=()=>new Promise(resolve=>resolves.push(resolve));
    f.component._refreshPreview=async rid=>previews.push(rid);
    const old=f.hooks.update[0]({roomId:2}),current=f.hooks.update[0]({roomId:3});
    resolves[1]({departments:[]});await current;await new Promise(r=>setTimeout(r,0));
    resolves[0]({departments:[]});await old;await new Promise(r=>setTimeout(r,0));
    assert.deepEqual(previews,[3]);
});
(async () => {
    let failed = 0;
    for(const [name, fn] of tests) {let timeout;try {await Promise.race([fn(),new Promise((_,reject)=>{timeout=setTimeout(()=>reject(new Error('test did not settle')),5000);})]); console.log('PASS', name);} catch(e) {failed++; console.log('FAIL', name, e.message);}finally{clearTimeout(timeout);}}
    console.log(JSON.stringify({tests: tests.length, failed})); process.exitCode = failed ? 1 : 0;
})();
