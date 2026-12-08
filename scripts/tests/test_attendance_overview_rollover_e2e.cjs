// ATT-OVERVIEW-ROLLOVER-001 (DEC-089): Comprehensive Playwright Chromium E2E test for
// Attendance Overview midnight rollover, continuous multi-day display, concurrency, and consumers.
// Uses controlled browser clocks & RPC clock simulation ONLY — never changes host/container OS clock.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('../../frontend/node_modules/playwright');

const BASE = 'http://127.0.0.1:18079';
const ARTIFACT = 'C:/Users/vuduc/.gemini/antigravity/brain/db78f6d8-f94f-48f0-996c-21c2f57bec71';
const SECRETS_PATH = 'C:/TANPHAT ONE/.local/dev-secrets.json';
const secrets = JSON.parse(fs.readFileSync(SECRETS_PATH, 'utf8'));

const VN_TZ = 'Asia/Ho_Chi_Minh';
const WEEKDAY_SHORT = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];
const WEEKDAY_FULL = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật'];

function toVnParts(utcMs) {
    const vnMs = utcMs + 7 * 3600 * 1000;
    const d = new Date(vnMs);
    const yyyy = d.getUTCFullYear();
    const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
    const dd = String(d.getUTCDate()).padStart(2, '0');
    const hh = String(d.getUTCHours()).padStart(2, '0');
    const mi = String(d.getUTCMinutes()).padStart(2, '0');
    const ss = String(d.getUTCSeconds()).padStart(2, '0');
    const iso = `${yyyy}-${mm}-${dd}`;
    const dmy = `${dd}/${mm}/${yyyy}`;
    // Next VN midnight in UTC ms
    const nextVnMidnightUtcMs = Date.UTC(yyyy, d.getUTCMonth(), d.getUTCDate() + 1, 0, 0, 0) - 7 * 3600 * 1000;
    const nextD = new Date(nextVnMidnightUtcMs + 7 * 3600 * 1000);
    const nextIso = `${nextD.getUTCFullYear()}-${String(nextD.getUTCMonth() + 1).padStart(2, '0')}-${String(nextD.getUTCDate()).padStart(2, '0')}`;
    const weekdayMon0 = (d.getUTCDay() + 6) % 7;
    return {
        iso,
        dmy,
        hhmmss: `${hh}:${mi}:${ss}`,
        nowLabel: `${hh}:${mi}:${ss} ${dmy}`,
        nowIso: `${iso}T${hh}:${mi}:${ss}+07:00`,
        nextIso,
        nextMidnightUtcMs: nextVnMidnightUtcMs,
        nextMidnightIso: `${nextIso}T00:00:00+07:00`,
        msUntilNextDay: Math.max(0, nextVnMidnightUtcMs - utcMs),
        weekdayMon0,
    };
}

function addDaysIso(iso, delta) {
    const dt = new Date(`${iso}T00:00:00Z`);
    dt.setUTCDate(dt.getUTCDate() + delta);
    return dt.toISOString().slice(0, 10);
}

function dmyOf(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
}

function weekdayMon0(iso) {
    const dt = new Date(`${iso}T00:00:00Z`);
    return (dt.getUTCDay() + 6) % 7;
}

function periodBounds(mode, anchorIso) {
    if (mode === 'week') {
        const w0 = weekdayMon0(anchorIso);
        const start = addDaysIso(anchorIso, -w0);
        const end = addDaysIso(start, 6);
        return {
            start,
            end,
            label: `${dmyOf(start)} – ${dmyOf(end)}`,
        };
    }
    if (mode === 'month') {
        const [y, m] = anchorIso.split('-').map(Number);
        const start = `${y}-${String(m).padStart(2, '0')}-01`;
        const lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate();
        const end = `${y}-${String(m).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`;
        return {
            start,
            end,
            label: `Tháng ${String(m).padStart(2, '0')}/${y}`,
        };
    }
    if (mode === 'day') {
        const wd = WEEKDAY_SHORT[weekdayMon0(anchorIso)];
        return { start: anchorIso, end: anchorIso, label: `${wd} ${dmyOf(anchorIso)}` };
    }
    return null;
}

function buildSimulatedOverview(baseReal, reqParams, nowUtcMs) {
    const vn = toVnParts(nowUtcMs);
    const todayIso = vn.iso;
    const mode = reqParams.mode || 'day';
    const follow = Boolean(reqParams.follow_current) && mode !== 'range';
    let start;
    let end;
    let anchor;
    let periodLabel;

    if (mode === 'range') {
        start = reqParams.from || todayIso;
        end = reqParams.to || start;
        anchor = start;
        periodLabel = `${dmyOf(start)} – ${dmyOf(end)}`;
    } else {
        anchor = follow ? todayIso : (reqParams.date || todayIso);
        const b = periodBounds(mode, anchor);
        start = b.start;
        end = b.end;
        periodLabel = b.label;
    }

    const depts = baseReal.departments?.length
        ? baseReal.departments
        : [{ id: 101, name: 'Phòng Kỹ thuật' }, { id: 102, name: 'Phòng Nhân sự' }];
    const targetDeptId = Number(reqParams.department_id || 0);
    const activeDept = depts.find((d) => d.id === targetDeptId) || depts[0];
    const search = (reqParams.search || '').trim().toLowerCase();

    const weekBounds = periodBounds('week', anchor);
    const trendStart = mode === 'day' ? weekBounds.start : start;
    const trendEnd = mode === 'day' ? weekBounds.end : end;

    // Generate deterministic rows for paging tests (15 rows total so page=2 & pageSize=10 really paginates!)
    const allEmployees = Array.from({ length: 15 }, (_, idx) => {
        const empId = 9001 + idx;
        const d = depts[idx < 12 ? 0 : (1 % depts.length)];
        return {
            id: empId,
            code: `TP${901 + idx}`,
            name: idx === 0 ? 'Nguyễn Minh Tuấn' : `Nhân sự Kiểm thử ${String(idx + 1).padStart(2, '0')}`,
            deptId: d.id,
            deptName: d.name,
        };
    });
    const scopedEmps = allEmployees.filter((emp) => {
        if (targetDeptId && emp.deptId !== targetDeptId) return false;
        if (search && !emp.name.toLowerCase().includes(search) && !emp.code.toLowerCase().includes(search)) return false;
        return true;
    });

    const classIso = start <= todayIso && todayIso <= end ? todayIso : (start > todayIso ? start : end);
    const isFreshMidnightDay = classIso === '2026-12-09' || classIso > '2026-12-09';
    const isHistoricalPunchedDay = classIso <= '2026-12-08';

    // Historical days have punches; rolled-over 2026-12-09 at 00:00 has 0 punches & approved leave note cleanly synced!
    const counts = isFreshMidnightDay
        ? { working: 0, done: 0, not_started: scopedEmps.length, unknown: 0 }
        : {
              working: Math.min(3, scopedEmps.length),
              done: Math.max(0, Math.min(4, scopedEmps.length - 3)),
              not_started: Math.max(0, scopedEmps.length - 7),
              unknown: 0,
          };

    const recent = isFreshMidnightDay || !scopedEmps.length
        ? []
        : [
              {
                  key: `${classIso}:punch1`,
                  employee_id: scopedEmps[0].id,
                  code: scopedEmps[0].code,
                  name: scopedEmps[0].name,
                  time: '17:32',
                  kind: 'out',
                  location: 'Văn phòng Tấn Phát',
              },
          ];

    const tableRowsAll = scopedEmps.map((emp, idx) => {
        if (isFreshMidnightDay) {
            return {
                employee_id: emp.id,
                name: emp.name,
                code: emp.code,
                department: emp.deptName,
                date: classIso,
                day_label: `${WEEKDAY_SHORT[weekdayMon0(classIso)]} ${dmyOf(classIso)}`,
                in: '',
                out: '',
                state: idx === 0 ? 'leave' : 'no_punch',
                state_label: idx === 0 ? 'Nghỉ đã xác nhận' : 'Chưa chấm công',
                late: null,
                day_note: idx === 0 ? `${dmyOf(classIso).slice(0, 5)}: Nghỉ phép đã duyệt — cả ngày` : '',
                source: '',
                cleared: false,
                can_delete: false,
            };
        }
        return {
            employee_id: emp.id,
            name: emp.name,
            code: emp.code,
            department: emp.deptName,
            date: classIso,
            day_label: `${WEEKDAY_SHORT[weekdayMon0(classIso)]} ${dmyOf(classIso)}`,
            in: '08:25',
            out: idx < 3 ? '' : '17:32',
            state: idx < 3 ? 'working' : 'out_recorded',
            state_label: idx < 3 ? 'Đang làm (chưa có giờ ra)' : 'Đủ giờ vào/ra',
            late: idx === 1 ? 15 : 0,
            day_note: idx === 0 ? `${dmyOf(classIso).slice(0, 5)}: Đơn đi muộn đã duyệt` : '',
            source: 'enti',
            cleared: false,
            can_delete: false,
        };
    });

    const pageSize = Number(reqParams.page_size || 100);
    const total = tableRowsAll.length;
    const pages = Math.max(1, Math.ceil(total / pageSize));
    const page = Math.min(Math.max(1, Number(reqParams.page || 1)), pages);
    const pageRows = tableRowsAll.slice((page - 1) * pageSize, page * pageSize);

    const trend = [];
    for (let d = trendStart; d <= trendEnd; d = addDaysIso(d, 1)) {
        const w = weekdayMon0(d);
        const fut = d > todayIso;
        trend.push({
            date: d,
            label: `${d.slice(8, 10)}/${d.slice(5, 7)}`,
            weekday: WEEKDAY_SHORT[w],
            weekday_full: WEEKDAY_FULL[w],
            future: fut,
            is_today: d === todayIso,
            selected: d >= start && d <= end,
            sunday: w === 6,
            people: fut ? 0 : scopedEmps.length,
            has_in: fut || d > '2026-12-08' ? 0 : Math.min(7, scopedEmps.length),
            has_out: fut || d > '2026-12-08' ? 0 : Math.min(4, scopedEmps.length),
            attention: fut ? 0 : 1,
            absent: 0,
            late_minutes: fut ? null : (d <= '2026-12-08' ? 15 : 0),
            late_people: fut ? 0 : (d <= '2026-12-08' ? 1 : 0),
            late_complete: true,
            counts: { out_recorded: fut ? 0 : (d <= '2026-12-08' ? 4 : 0) },
            groups: fut
                ? { working: 0, done: 0, not_started: 0, unknown: 0 }
                : (d <= '2026-12-08'
                    ? { working: 3, done: 4, not_started: Math.max(0, scopedEmps.length - 7), unknown: 0 }
                    : { working: 0, done: 0, not_started: scopedEmps.length, unknown: 0 }),
            group_day: d === classIso,
        });
    }

    return {
        ...baseReal,
        mode,
        date: anchor,
        start,
        end,
        today: todayIso,
        follow_current: follow,
        server_time: {
            tz: VN_TZ,
            today: todayIso,
            now_iso: vn.nowIso,
            now_label: vn.nowLabel,
            now_ms: nowUtcMs,
            next_day: vn.nextIso,
            next_midnight_iso: vn.nextMidnightIso,
            next_midnight_ms: vn.nextMidnightUtcMs,
            ms_until_next_day: vn.msUntilNextDay,
        },
        period_label: periodLabel,
        trend_label: mode === 'day' ? `Tuần ${dmyOf(trendStart)} – ${dmyOf(trendEnd)}` : periodLabel,
        future: start > todayIso,
        includes_today: start <= todayIso && todayIso <= end,
        department_id: targetDeptId,
        search: reqParams.search || '',
        status: reqParams.status || 'attention',
        can_admin_edit: true,
        can_export: true,
        departments: depts,
        kpis: {
            ...baseReal.kpis,
            people: scopedEmps.length,
        },
        groups: {
            date: classIso,
            date_label: `${WEEKDAY_SHORT[weekdayMon0(classIso)]} ${dmyOf(classIso)}`,
            is_today: classIso === todayIso,
            basis: mode === 'day' ? 'day' : (start <= todayIso && todayIso <= end ? 'today' : 'start'),
            note: mode === 'day' ? '' : 'Thẻ tính theo hôm nay',
            people: scopedEmps.length,
            total: scopedEmps.length,
            counts,
            reasons: {},
            reason_labels: baseReal.groups?.reason_labels || {},
            excluded: 0,
            live_ok: true,
            labels: baseReal.groups?.labels || {
                working: 'Đang làm',
                done: 'Đã về',
                not_started: 'Chưa đi làm',
                unknown: 'Chưa xác định',
            },
            hints: baseReal.groups?.hints || {
                working: 'Đang làm',
                done: 'Đã về',
                not_started: 'Chưa đi làm',
                unknown: 'Chưa xác định',
            },
        },
        recent,
        recent_info: {
            mode: 'daily',
            title: 'Chấm công gần nhất',
            hint: 'Hiển thị theo ngày',
            date: classIso,
            date_label: `${WEEKDAY_SHORT[weekdayMon0(classIso)]} ${dmyOf(classIso)}`,
        },
        trend,
        rows: pageRows,
        total,
        page,
        page_size: pageSize,
        page_count: pages,
        pages,
        source: {
            ...(baseReal.source || {}),
            connected: true,
            auto: true,
            cron_active: true,
            health: 'ok',
            updated_at: '23:55:00 08/12/2026', // Deliberately fixed ENTI sync stamp so we verify screen vs source separation!
            error: '',
            error_at: '',
        },
    };
}

function buildSimulatedGroup(reqParams, nowUtcMs, baseReal) {
    const vn = toVnParts(nowUtcMs);
    const todayIso = vn.iso;
    const follow = Boolean(reqParams.follow_current) && reqParams.mode !== 'range';
    const classIso = follow ? todayIso : (reqParams.class_date || reqParams.date || todayIso);
    const group = reqParams.group || 'working';
    const isFreshMidnightDay = classIso >= '2026-12-09';
    const rows = isFreshMidnightDay && group !== 'not_started'
        ? []
        : [
              {
                  stt: 1,
                  employee_id: 9001,
                  code: 'TP901',
                  name: 'Nguyễn Minh Tuấn',
                  department: 'Phòng Kỹ thuật',
                  date: classIso,
                  in: isFreshMidnightDay ? '' : '08:25',
                  out: group === 'done' && !isFreshMidnightDay ? '17:32' : '',
                  note: isFreshMidnightDay ? 'Nghỉ phép đã duyệt — cả ngày' : '',
                  can_delete: false,
                  cleared: false,
              },
          ];
    return {
        group,
        label: baseReal?.groups?.labels?.[group] || group,
        hint: baseReal?.groups?.hints?.[group] || '',
        class_date: classIso,
        date_label: `${WEEKDAY_SHORT[weekdayMon0(classIso)]} ${dmyOf(classIso)}`,
        is_today: classIso === todayIso,
        group_total: isFreshMidnightDay ? (group === 'not_started' ? 15 : 0) : 3,
        counts: isFreshMidnightDay ? { working: 0, done: 0, not_started: 15, unknown: 0 } : { working: 3, done: 4, not_started: 8, unknown: 0 },
        reasons: {},
        live_ok: true,
        departments: [{ id: 101, name: 'Phòng Kỹ thuật', count: rows.length }],
        dept: Number(reqParams.dept || 0),
        q: reqParams.q || '',
        rows,
        sizes: [10, 20, 50, 100],
        updated_at: '23:55:00 08/12/2026',
        health: 'ok',
        can_admin_edit: Boolean(baseReal?.can_admin_edit),
        total: rows.length,
        page: 1,
        page_size: Number(reqParams.page_size || 100),
        page_count: 1,
        pages: 1,
    };
}

async function waitForDateValue(page, expected) {
    const inp = page.locator('.o_tp_att_period input[type="date"]').first();
    for (let i = 0; i < 20; i += 1) {
        if ((await inp.inputValue()) === expected) {
            return;
        }
        await page.waitForTimeout(50);
    }
    assert.equal(await inp.inputValue(), expected);
}

async function runMainScenarios() {
    const browser = await chromium.launch({ headless: true });
    const trace = [];
    const results = [];

    try {
        // =========================================================================
        // Context A (Default desktop): Scenarios 1..8, 10..15, Continuous Display
        // =========================================================================
        const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const page = await ctx.newPage();
        page.setDefaultTimeout(30000);

        const consoleErrors = [];
        const pageErrors = [];
        page.on('console', (msg) => {
            if (msg.type() === 'error') {
                const text = msg.text();
                // Intentional simulated offline/500 tests produce Chromium network console entries; assert ZERO JS/app console errors.
                if (!text.includes('net::ERR_FAILED') && !text.includes('net::ERR_INTERNET_DISCONNECTED') && !text.includes('500')) {
                    consoleErrors.push(text);
                }
            }
        });
        page.on('pageerror', (err) => pageErrors.push(String(err)));

        // Install timer/listener leak instrumentation on window BEFORE loading webclient
        await page.addInitScript(() => {
            const state = {
                intervals: new Set(),
                docVisListeners: new Set(),
                winFocusListeners: new Set(),
                winOnlineListeners: new Set(),
            };
            const origSetInterval = window.setInterval.bind(window);
            const origClearInterval = window.clearInterval.bind(window);
            window.setInterval = function (...args) {
                const id = origSetInterval(...args);
                state.intervals.add(id);
                return id;
            };
            window.clearInterval = function (id) {
                state.intervals.delete(id);
                return origClearInterval(id);
            };
            const origDocAdd = Document.prototype.addEventListener;
            const origDocRem = Document.prototype.removeEventListener;
            Document.prototype.addEventListener = function (type, fn, opts) {
                if (this === document && type === 'visibilitychange') state.docVisListeners.add(fn);
                return origDocAdd.call(this, type, fn, opts);
            };
            Document.prototype.removeEventListener = function (type, fn, opts) {
                if (this === document && type === 'visibilitychange') state.docVisListeners.delete(fn);
                return origDocRem.call(this, type, fn, opts);
            };
            const origWinAdd = Window.prototype.addEventListener;
            const origWinRem = Window.prototype.removeEventListener;
            Window.prototype.addEventListener = function (type, fn, opts) {
                if (this === window && type === 'focus') state.winFocusListeners.add(fn);
                if (this === window && type === 'online') state.winOnlineListeners.add(fn);
                return origWinAdd.call(this, type, fn, opts);
            };
            Window.prototype.removeEventListener = function (type, fn, opts) {
                if (this === window && type === 'focus') state.winFocusListeners.delete(fn);
                if (this === window && type === 'online') state.winOnlineListeners.delete(fn);
                return origWinRem.call(this, type, fn, opts);
            };
            window.__tpLeakCounters = () => ({
                intervals: state.intervals.size,
                vis: state.docVisListeners.size,
                focus: state.winFocusListeners.size,
                online: state.winOnlineListeners.size,
                charts: window.Chart?.instances ? Object.keys(window.Chart.instances).length : 0,
            });
            // Allow deterministic hidden-tab test (Scenario 4) by overriding document.hidden/visibilityState cleanly
            let fakeHidden = false;
            Object.defineProperty(document, 'hidden', { configurable: true, get: () => fakeHidden });
            Object.defineProperty(document, 'visibilityState', {
                configurable: true,
                get: () => (fakeHidden ? 'hidden' : 'visible'),
            });
            window.__tpSetHidden = (val) => {
                fakeHidden = Boolean(val);
                document.dispatchEvent(new Event('visibilitychange'));
            };
        });

        // Start controlled clock at 2026-12-08 23:59:50+07:00
        let simNowUtcMs = Date.parse('2026-12-08T16:59:50.000Z');
        await page.clock.install({ time: new Date(simNowUtcMs) });

        let realTemplate = null;
        let nextOverride = null; // { mode, delayMs, forceOffline, forceSessionExpired, releaseGate }
        let overviewCallCount = 0;
        const exportLog = [];
        let holdNextExport = null;

        await page.route('**/web/dataset/call_kw/tp.hr.attendance.day/tp_overview', async (route) => {
            overviewCallCount += 1;
            const post = route.request().postDataJSON();
            const reqParams = post?.params?.args?.[0] || {};
            const snapshotUtcMs = simNowUtcMs;

            if (!realTemplate) {
                const resp = await route.fetch();
                const j = await resp.json();
                realTemplate = j.result;
                const simulated = buildSimulatedOverview(realTemplate, reqParams, snapshotUtcMs);
                trace.push({
                    step: 'initial',
                    requestedDate: reqParams.date,
                    followCurrent: reqParams.follow_current,
                    backendToday: simulated.today,
                    appliedDate: simulated.date,
                    page: simulated.page,
                });
                await route.fulfill({ response: resp, json: { jsonrpc: '2.0', id: post.id, result: simulated } });
                return;
            }

            if (nextOverride?.forceOffline) {
                trace.push({ step: 'forced_abort', requestedDate: reqParams.date, followCurrent: reqParams.follow_current });
                await route.abort('failed');
                return;
            }
            if (nextOverride?.forceSessionExpired) {
                trace.push({ step: 'forced_session_expired' });
                await route.fulfill({
                    status: 200,
                    contentType: 'application/json',
                    body: JSON.stringify({
                        jsonrpc: '2.0',
                        id: post.id,
                        error: {
                            code: 100,
                            message: 'Odoo Session Expired',
                            data: { name: 'odoo.http.SessionExpiredException', message: 'Phiên làm việc đã hết hạn.' },
                        },
                    }),
                });
                return;
            }

            if (nextOverride?.holdGate) {
                const gate = nextOverride.holdGate;
                nextOverride.holdGate = null;
                await gate.promise;
            }

            const simulated = buildSimulatedOverview(realTemplate, reqParams, snapshotUtcMs);
            trace.push({
                step: nextOverride?.tag || `call_${overviewCallCount}`,
                requestedDate: reqParams.date,
                followCurrent: reqParams.follow_current,
                mode: reqParams.mode,
                page: reqParams.page,
                dept: reqParams.department_id,
                search: reqParams.search,
                backendToday: simulated.today,
                appliedDate: simulated.date,
                nowLabel: simulated.server_time.now_label,
            });
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({ jsonrpc: '2.0', id: post.id, result: simulated }),
            });
        });

        await page.route('**/web/dataset/call_kw/tp.hr.attendance.day/tp_overview_group', async (route) => {
            const post = route.request().postDataJSON();
            const reqParams = post?.params?.args?.[0] || {};
            const sim = buildSimulatedGroup(reqParams, simNowUtcMs, realTemplate);
            trace.push({ step: 'group_dialog', group: sim.group, classDate: sim.class_date, page: reqParams.page });
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({ jsonrpc: '2.0', id: post.id, result: sim }),
            });
        });

        await page.route('**/web/dataset/call_kw/tp.hr.attendance.day/tp_admin_day_info', async (route) => {
            const post = route.request().postDataJSON();
            const args = post?.params?.args || [];
            const workDate = args[1] || '2027-01-02';
            const vn = toVnParts(simNowUtcMs);
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                    jsonrpc: '2.0',
                    id: post.id,
                    result: {
                        today: vn.iso,
                        weekday_full: WEEKDAY_FULL[weekdayMon0(workDate)],
                        date_display: dmyOf(workDate),
                        in: '08:25:00',
                        out: '',
                        location: 'Văn phòng Tấn Phát',
                        state_label: 'Đang làm',
                        source_label: 'ENTI',
                        pending: '',
                        future: false,
                        locked: false,
                        is_cleared: false,
                        corrected: false,
                        can_delete: false,
                        history: [],
                    },
                }),
            });
        });

        await page.route('**/web/dataset/call_kw/tp.hr.attendance.day/tp_export_sheet', async (route) => {
            const post = route.request().postDataJSON();
            const reqParams = post?.params?.args?.[0] || {};
            exportLog.push(reqParams);
            if (holdNextExport) {
                const g = holdNextExport;
                holdNextExport = null;
                await g.promise;
            }
            // Return minimal valid base64 blob
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                    jsonrpc: '2.0',
                    id: post.id,
                    result: { filename: `Bang_cong_${reqParams.from || reqParams.date}.xlsx`, data: Buffer.from('PK').toString('base64') },
                }),
            });
        });

        // Authenticate against real Odoo 18079
        const authRes = await ctx.request.post(`${BASE}/web/session/authenticate`, {
            data: { jsonrpc: '2.0', method: 'call', params: { db: 'tp_tanphat_test', login: 'admin', password: secrets.admin } },
        });
        const authJson = await authRes.json();
        assert(authJson.result?.uid, 'Authentication to tp_tanphat_test failed');

        // Open Tổng quan chấm công
        await page.goto(`${BASE}/app/cham-cong/tong-quan`, { waitUntil: 'domcontentloaded' });
        await page.locator('.o_tp_att_ov_kpi').first().waitFor({ timeout: 30000 });
        await page.clock.runFor(400);

        // Verify initial 23:59:50 state & separated screen vs ENTI source status (Continuous #5)
        assert.equal(await page.locator('.o_tp_att_subtitle').innerText(), 'Hôm nay · T3 08/12/2026');
        assert.equal(await page.locator('.o_tp_att_screen_updated').innerText(), '23:59:50 08/12/2026');
        assert.match(await page.locator('.o_tp_att_source_meta').innerText(), /Đồng bộ tự động bình thường.*23:55:00 08\/12\/2026/);
        await page.screenshot({ path: `${ARTIFACT}/att_after_2359.png`, fullPage: false });

        // -------------------------------------------------------------------------
        // SCENARIO 1 & 2: Active tab crosses 23:59 -> 00:00 VN WITHOUT F5 or bus punch
        // Also Scenario 13: All widgets sync cleanly + dept/search kept + page 2->1
        // -------------------------------------------------------------------------
        // First filter dept, search, switch pageSize=10, go to page 2!
        const firstDeptVal = await page.locator('select[aria-label="Lọc phòng ban"] option').nth(1).getAttribute('value');
        if (firstDeptVal) {
            await page.locator('select[aria-label="Lọc phòng ban"]').selectOption(firstDeptVal);
            await page.clock.runFor(200);
        }
        await page.locator('select[aria-label="Lọc tình trạng của bảng"]').selectOption('all');
        await page.clock.runFor(200);
        await page.locator('select[aria-label="Số dòng mỗi trang"]').selectOption('10');
        await page.locator('button[aria-label="Trang sau"]:not([disabled])').waitFor({ timeout: 10000 });
        await page.locator('button[aria-label="Trang sau"]').click();
        await page.clock.runFor(200);
        const expectedTotal = firstDeptVal ? 12 : 15;
        await page.locator('.o_tp_att_pager', { hasText: `11–${expectedTotal} / ${expectedTotal}` }).waitFor({ timeout: 10000 });

        simNowUtcMs = Date.parse('2026-12-08T17:00:02.000Z'); // 00:00:02+07:00 on 09/12/2026
        await page.clock.runFor(12000);
        await page.waitForTimeout(200);

        assert.equal(await page.locator('.o_tp_att_subtitle').innerText(), 'Hôm nay · T4 09/12/2026');
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-09');
        if (firstDeptVal) {
            assert.equal(await page.locator('select[aria-label="Lọc phòng ban"]').inputValue(), firstDeptVal, 'Department filter must be preserved across rollover');
        }
        assert.equal(await page.locator('.o_tp_att_ov_kpi.o_working strong').innerText(), '0');
        assert.equal(await page.locator('.o_tp_att_ov_kpi.o_done strong').innerText(), '0');
        assert.equal(await page.locator('.o_tp_att_ov_kpi.o_not_started strong').innerText(), String(expectedTotal));
        assert.match(await page.locator('.o_tp_att_ov_recent_table').innerText(), /Chưa có lượt chấm công trong ngày này/);
        assert.match(await page.locator('.o_tp_att_ov_table').innerText(), /09\/12: Nghỉ phép đã duyệt — cả ngày/);
        assert.match(await page.locator('.o_tp_att_pager').innerText(), new RegExp(`1–10 / ${expectedTotal}`), 'Pagination must reset to page 1 on rollover');
        // Now clear department filter cleanly so subsequent tests see all 15 rows
        if (firstDeptVal) {
            await page.locator('select[aria-label="Lọc phòng ban"]').selectOption('');
            await page.clock.runFor(200);
        }
        assert.match(await page.locator('.o_tp_att_source_badge').innerText(), /Đồng bộ tự động bình thường/, '0 punches must NOT mark ENTI disconnected');
        await page.evaluate(() => document.querySelector('.o_tp_att_ov')?.scrollTo(0, 0));
        await page.waitForTimeout(100);
        await page.screenshot({ path: `${ARTIFACT}/att_after_0000_rollover.png`, fullPage: false });
        results.push('Scenarios 1, 2, 13 & Continuous #5 PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 11: Rollover arrives DURING in-flight Excel export
        // -------------------------------------------------------------------------
        let releaseExport;
        holdNextExport = { promise: new Promise((r) => { releaseExport = r; }) };
        await page.locator('button.o_tp_att_ov_export').click();
        // Now export is in-flight for 2026-12-09! Jump across midnight to 2026-12-10 while export is pending!
        simNowUtcMs = Date.parse('2026-12-09T17:00:05.000Z'); // 00:00:05 on 10/12/2026
        await page.clock.runFor(6000);
        // Verify export params stayed frozen at 2026-12-09 AND dashboard waited until export finished
        assert.equal(exportLog.at(-1).from, '2026-12-09');
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-09');
        releaseExport();
        await page.clock.runFor(500);
        await page.waitForTimeout(200);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-10', 'Queued rollover must flush right after export ends');
        results.push('Scenario 11 (export freeze + queued rollover flush) PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 10: Slow stale earlier-day response arrives AFTER newer-day response
        // -------------------------------------------------------------------------
        let releaseSlowOld;
        const slowOldGate = { promise: new Promise((r) => { releaseSlowOld = r; }) };
        nextOverride = { holdGate: slowOldGate, tag: 'slow_old_dec10' };
        await page.clock.runFor(4500); // fires slow poll (req N) while simNowUtcMs is still Dec 10!
        nextOverride = null;
        // Now advance past midnight to Dec 11 and fire a superseding load (req N+1) that finishes FIRST
        simNowUtcMs = Date.parse('2026-12-10T17:00:05.000Z'); // 11/12/2026
        await page.locator('button.o_tp_att_today_btn').click();
        await page.clock.runFor(300);
        await page.waitForTimeout(150);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-11');
        // Now release slow Dec 10 response (req N) — must be rejected cleanly with zero loop!
        const callsBeforeStaleResolve = overviewCallCount;
        releaseSlowOld();
        await page.clock.runFor(400);
        await page.waitForTimeout(150);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-11', 'Slow old response must NOT overwrite Dec 11');
        assert.equal(overviewCallCount, callsBeforeStaleResolve, 'Rejected stale response must NOT trigger an infinite refresh loop');
        results.push('Scenario 10 (stale slow response blocked) PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 3: Machine sleep overnight (Sync at 23:30 VN -> sleep +9h -> wake 08:30 VN next day)
        // -------------------------------------------------------------------------
        simNowUtcMs = Date.parse('2026-12-11T16:30:00.000Z'); // Dec 11 23:30:00 VN
        await page.clock.runFor(4500);
        await page.waitForTimeout(150);
        simNowUtcMs = Date.parse('2026-12-12T01:30:00.000Z'); // Dec 12 08:30:00 VN (+9h sleep)
        await page.clock.fastForward(9 * 3600 * 1000);
        await page.evaluate(() => {
            window.dispatchEvent(new Event('focus'));
            window.dispatchEvent(new Event('pageshow'));
        });
        await page.clock.runFor(300);
        await page.waitForTimeout(200);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-12');
        results.push('Scenario 3 (overnight sleep wake via focus/pageshow) PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 4: Tab hidden across midnight (0 polls while hidden -> immediate update on visible)
        // -------------------------------------------------------------------------
        simNowUtcMs = Date.parse('2026-12-12T16:59:55.000Z'); // Dec 12 23:59:55 VN
        await page.clock.runFor(4500);
        await page.waitForTimeout(150);
        await page.evaluate(() => window.__tpSetHidden(true));
        const callsBeforeHide = overviewCallCount;
        simNowUtcMs = Date.parse('2026-12-12T17:00:05.000Z'); // Dec 13 00:00:05 VN
        await page.clock.runFor(12000);
        assert.equal(overviewCallCount, callsBeforeHide, 'Hidden tab must NOT poll backend');
        await page.evaluate(() => window.__tpSetHidden(false));
        await page.clock.runFor(300);
        await page.waitForTimeout(200);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-13');
        results.push('Scenario 4 (hidden tab zero-poll + instant wake on visible) PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 5 & Continuous #6: Offline across midnight -> warning + kept data + bounded retry -> online recovery
        // -------------------------------------------------------------------------
        simNowUtcMs = Date.parse('2026-12-13T16:59:55.000Z'); // Dec 13 23:59:55 VN
        await page.clock.runFor(4500);
        await page.locator('.o_tp_att_screen_updated', { hasText: '23:59:55 13/12/2026' }).waitFor({ timeout: 5000 });
        nextOverride = { forceOffline: true };
        await ctx.setOffline(true);
        await page.evaluate(() => window.dispatchEvent(new Event('offline')));
        await page.waitForTimeout(100);
        simNowUtcMs = Date.parse('2026-12-13T17:00:05.000Z'); // Dec 14 00:00:05 VN
        // Re-enable network failures via mocked abort while page navigator sees offline/failure
        await ctx.setOffline(false);
        const beforeRetryCalls = overviewCallCount;
        // Run 130s of intervals under forced failure -> crosses midnight + hits MAX_SILENT_FAILURES (6) cap
        await page.clock.runFor(130000);
        await page.waitForTimeout(150);
        const cappedFailures = overviewCallCount - beforeRetryCalls;
        assert(cappedFailures >= 1 && cappedFailures <= 7, `Expected bounded retry 1..7 calls, got ${cappedFailures}`);
        const syncBanner = page.locator('.o_tp_att_ov_sync_banner');
        await syncBanner.waitFor({ timeout: 5000 });
        const bannerText = await syncBanner.innerText();
        assert.match(bannerText, /13\/12\/2026/, 'Warning must display last successful date, never fake 14/12');
        assert.match(bannerText, /Đã qua mốc ngày mới/, 'Warning must note midnight crossed while disconnected');
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-13', 'Must NOT relabel old data as 14/12 while offline');
        await page.evaluate(() => document.querySelector('.o_tp_att_ov')?.scrollTo(0, 0));
        await page.waitForTimeout(100);
        await page.screenshot({ path: `${ARTIFACT}/att_after_offline_warning.png`, fullPage: false });

        // Restore connectivity -> online event triggers immediate recovery to 14/12
        nextOverride = null;
        await page.evaluate(() => window.dispatchEvent(new Event('online')));
        await page.clock.runFor(300);
        await page.waitForTimeout(200);
        assert.equal(await syncBanner.count(), 0, 'Warning banner must clear on recovery');
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-14');
        results.push(`Scenario 5 & Continuous #6 (offline warning + bounded ${cappedFailures} retries + online recovery) PASS`);

        // -------------------------------------------------------------------------
        // SCENARIO 6 & 7: Pinned historical date stays pinned; "Hôm nay" recovers after stale tab
        // -------------------------------------------------------------------------
        const dateInput = page.locator('.o_tp_att_period input[type="date"]');
        await dateInput.fill('2026-12-05');
        await dateInput.dispatchEvent('change');
        await page.clock.runFor(300);
        await page.waitForTimeout(150);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-05');

        // Advance past midnight while viewing 05/12 -> must remain on 05/12!
        simNowUtcMs = Date.parse('2026-12-14T17:05:00.000Z'); // 15/12/2026
        await page.clock.runFor(8000);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-05', 'Historical date must remain pinned across midnight');

        // Scenario 6b: "Khoảng ngày" also stays pinned across midnight; then "Hôm nay" (Scenario 7) resumes follow_current
        await page.locator('.o_tp_att_segment').getByRole('button', { name: 'Khoảng ngày', exact: true }).click();
        await page.clock.runFor(300);
        await page.waitForTimeout(150);
        assert.equal(await page.locator('.o_tp_att_ov_range input[type="date"]').first().inputValue(), '2026-12-05');
        simNowUtcMs = Date.parse('2026-12-15T17:05:00.000Z'); // 16/12/2026
        await page.clock.runFor(8000);
        assert.equal(await page.locator('.o_tp_att_ov_range input[type="date"]').first().inputValue(), '2026-12-05', 'Custom range must stay pinned across midnight');
        await page.locator('.o_tp_att_segment').getByRole('button', { name: 'Ngày', exact: true }).click();
        await page.clock.runFor(300);
        await page.waitForTimeout(150);

        // Scenario 7: Click "Hôm nay" (even after idle/pinned date) -> sends date:"" & follow_current:true -> 16/12
        await page.locator('button.o_tp_att_today_btn').click();
        await page.clock.runFor(300);
        await waitForDateValue(page, '2026-12-16');
        assert.equal(trace.at(-1).followCurrent, true);
        assert.equal(trace.at(-1).requestedDate, '');
        results.push('Scenarios 6 & 7 (pinned date & range stay, Hôm nay resumes follow_current) PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 8: Week & Month/Year boundary rollovers in UI
        // -------------------------------------------------------------------------
        // Week: 2026-12-20 (Sun 23:59:55) -> 2026-12-21 (Mon 00:00:05)
        simNowUtcMs = Date.parse('2026-12-20T16:59:55.000Z'); // Sun 23:59:55 VN
        await page.locator('.o_tp_att_segment').getByRole('button', { name: 'Tuần', exact: true }).click();
        await page.clock.runFor(300);
        await page.waitForTimeout(150);
        assert.match(await page.locator('.o_tp_att_subtitle').innerText(), /14\/12\/2026 – 20\/12\/2026/);
        simNowUtcMs = Date.parse('2026-12-20T17:00:05.000Z'); // Mon 00:00:05 VN
        await page.clock.runFor(11000);
        await page.waitForTimeout(150);
        assert.match(await page.locator('.o_tp_att_subtitle').innerText(), /21\/12\/2026 – 27\/12\/2026/, 'Week mode must advance at Sunday->Monday midnight');

        // Month & Year: 2026-12-31 23:59:55 -> 2027-01-01 00:00:05
        simNowUtcMs = Date.parse('2026-12-31T16:59:55.000Z');
        await page.locator('.o_tp_att_segment').getByRole('button', { name: 'Tháng', exact: true }).click();
        await page.clock.runFor(300);
        await page.waitForTimeout(150);
        assert.equal(await page.locator('.o_tp_att_subtitle').innerText(), 'Tháng 12/2026');
        simNowUtcMs = Date.parse('2026-12-31T17:00:05.000Z');
        await page.clock.runFor(11000);
        await page.waitForTimeout(150);
        assert.equal(await page.locator('.o_tp_att_subtitle').innerText(), 'Tháng 01/2027', 'Month mode must advance across year boundary Dec 2026 -> Jan 2027');

        // Return to Day mode via "Ngày" (follows current -> 01/01/2027)
        await page.locator('.o_tp_att_segment').getByRole('button', { name: 'Ngày', exact: true }).click();
        await page.clock.runFor(300);
        await waitForDateValue(page, '2027-01-01');
        results.push('Scenario 8 (week, month, year boundary rollover) PASS');

        // -------------------------------------------------------------------------
        // SCENARIO 12: Open GroupDialog follows rollover; Open AdminEditDayDialog preserves frozen target & draft
        // -------------------------------------------------------------------------
        await page.locator('.o_tp_att_ov_kpi.o_not_started').click();
        await page.locator('.o_tp_att_gd').waitFor({ timeout: 10000 });
        assert.match(await page.locator('.o_tp_att_gd .modal-title').innerText(), /01\/01\/2027/);
        simNowUtcMs = Date.parse('2027-01-01T16:59:55.000Z'); // Sync near midnight first
        await page.clock.runFor(4500);
        simNowUtcMs = Date.parse('2027-01-01T17:00:05.000Z'); // 02/01/2027 VN
        await page.clock.runFor(11000);
        await page.waitForTimeout(200);
        assert.match(await page.locator('.o_tp_att_gd .modal-title').innerText(), /02\/01\/2027/, 'Open GroupDialog must follow dashboard rollover');
        await page.locator('.o_tp_att_gd button:has-text("Đóng")').click();
        await page.clock.runFor(200);

        // Open AdminEditDayDialog on row 1 (02/01/2027) and type unsaved reason
        await page.locator('.o_tp_att_ov_table tbody tr button:has-text("Sửa")').first().click();
        await page.locator('#tp_att_admin_edit_reason').waitFor({ timeout: 10000 });
        const draftReason = 'Giữ nguyên dữ liệu đang nhập khi qua ngày';
        await page.locator('#tp_att_admin_edit_reason').fill(draftReason);
        assert.equal(await page.locator('#tp_att_admin_edit_date').inputValue(), '2027-01-02');

        simNowUtcMs = Date.parse('2027-01-02T16:59:55.000Z');
        await page.clock.runFor(4500);
        simNowUtcMs = Date.parse('2027-01-02T17:00:05.000Z'); // Dashboard rolls to 03/01/2027
        await page.clock.runFor(11000);
        await page.waitForTimeout(200);
        assert.equal(await page.locator('.o_tp_att_period input[type="date"]').inputValue(), '2027-01-03');
        assert.equal(await page.locator('#tp_att_admin_edit_date').inputValue(), '2027-01-02', 'AdminEditDayDialog target date must stay frozen on 2027-01-02');
        assert.equal(await page.locator('#tp_att_admin_edit_reason').inputValue(), draftReason, 'Unsaved admin form text must stay intact');
        await page.locator('.modal-dialog button:has-text("Hủy")').click();
        await page.clock.runFor(200);
        results.push('Scenario 12 (GroupDialog follows rollover; AdminEditDayDialog preserves date & draft) PASS');

        // -------------------------------------------------------------------------
        // Continuous #8: SessionExpired renders explicit relogin banner without blank screen
        // -------------------------------------------------------------------------
        nextOverride = { forceSessionExpired: true };
        await page.clock.runFor(5000);
        await page.waitForTimeout(200);
        const authBanner = page.locator('.o_tp_att_ov_auth_banner');
        await authBanner.waitFor({ timeout: 10000 });
        assert.match(await authBanner.innerText(), /Phiên đăng nhập đã hết hạn/);
        assert(await authBanner.locator('button:has-text("Đăng nhập lại")').isVisible());
        const callsAfterAuth = overviewCallCount;
        await page.clock.runFor(10000);
        assert.equal(overviewCallCount, callsAfterAuth, 'Polling must pause after SessionExpired until user retries');
        await page.evaluate(() => document.querySelector('.o_tp_att_ov')?.scrollTo(0, 0));
        await page.waitForTimeout(100);
        await page.screenshot({ path: `${ARTIFACT}/att_after_auth_expired.png`, fullPage: false });
        nextOverride = null;
        results.push('Continuous #8 (SessionExpired banner + pause polling) PASS');

        assert.deepEqual(pageErrors, [], `Unexpected page errors: ${pageErrors.join(' | ')}`);
        assert.deepEqual(consoleErrors, [], `Unexpected console errors: ${consoleErrors.join(' | ')}`);
        await ctx.close();

        // =========================================================================
        // Context B (America/Los_Angeles TZ — Scenario 9)
        // =========================================================================
        const ctxLa = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: 'America/Los_Angeles' });
        const pageLa = await ctxLa.newPage();
        let laNowMs = Date.parse('2026-12-08T16:59:50.000Z'); // Dec 8 08:59:50 AM in Los Angeles, Dec 8 23:59:50 VN
        await pageLa.clock.install({ time: new Date(laNowMs) });
        await pageLa.route('**/web/dataset/call_kw/tp.hr.attendance.day/tp_overview', async (route) => {
            const post = route.request().postDataJSON();
            const reqParams = post?.params?.args?.[0] || {};
            const sim = buildSimulatedOverview(realTemplate, reqParams, laNowMs);
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({ jsonrpc: '2.0', id: post.id, result: sim }),
            });
        });
        const laAuth = await ctxLa.request.post(`${BASE}/web/session/authenticate`, {
            data: { jsonrpc: '2.0', method: 'call', params: { db: 'tp_tanphat_test', login: 'admin', password: secrets.admin } },
        });
        assert((await laAuth.json()).result?.uid);
        await pageLa.goto(`${BASE}/app/cham-cong/tong-quan`, { waitUntil: 'domcontentloaded' });
        await pageLa.locator('.o_tp_att_period input[type="date"]').waitFor({ timeout: 25000 });
        await pageLa.clock.runFor(400);
        assert.equal(await pageLa.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-08');
        laNowMs = Date.parse('2026-12-08T17:00:05.000Z'); // Still Dec 8 AM in LA, already Dec 9 in VN!
        await pageLa.clock.runFor(11000);
        await pageLa.waitForTimeout(200);
        assert.equal(await pageLa.locator('.o_tp_att_period input[type="date"]').inputValue(), '2026-12-09', 'VN rollover must ignore browser LA timezone');
        results.push('Scenario 9 (America/Los_Angeles browser follows VN business day) PASS');
        await ctxLa.close();

        // =========================================================================
        // Context C (Real Backend Consumers + Mount/Unmount Leak Check — Scenario 14 & Continuous #7)
        // =========================================================================
        const ctxLeak = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const pageLeak = await ctxLeak.newPage();
        const leakErrors = [];
        pageLeak.on('pageerror', (e) => leakErrors.push(String(e)));
        await pageLeak.addInitScript(() => {
            const st = { intervals: 0, vis: 0, focus: 0, online: 0 };
            const oSI = window.setInterval.bind(window);
            const oCI = window.clearInterval.bind(window);
            const active = new Set();
            window.setInterval = (...a) => {
                const id = oSI(...a);
                active.add(id);
                return id;
            };
            window.clearInterval = (id) => {
                active.delete(id);
                return oCI(id);
            };
            const oDA = Document.prototype.addEventListener;
            const oDR = Document.prototype.removeEventListener;
            const dMap = new Set();
            Document.prototype.addEventListener = function (t, f, o) {
                if (this === document && t === 'visibilitychange') dMap.add(f);
                return oDA.call(this, t, f, o);
            };
            Document.prototype.removeEventListener = function (t, f, o) {
                if (this === document && t === 'visibilitychange') dMap.delete(f);
                return oDR.call(this, t, f, o);
            };
            window.__tpSnap = () => ({
                intervals: active.size,
                vis: dMap.size,
                charts: window.Chart?.instances ? Object.keys(window.Chart.instances).length : 0,
            });
        });
        const leakAuth = await ctxLeak.request.post(`${BASE}/web/session/authenticate`, {
            data: { jsonrpc: '2.0', method: 'call', params: { db: 'tp_tanphat_test', login: 'admin', password: secrets.admin } },
        });
        assert((await leakAuth.json()).result?.uid);

        // Open real Tổng quan first and wait for Chart.js canvases to settle
        await pageLeak.goto(`${BASE}/app/cham-cong/tong-quan`, { waitUntil: 'domcontentloaded' });
        await pageLeak.locator('.o_tp_att_ov_kpi').first().waitFor({ timeout: 25000 });
        await pageLeak.waitForTimeout(500);
        const snapFirst = await pageLeak.evaluate(() => window.__tpSnap());

        // Navigate away & back 5 times using client sidebar links (SPA component mount/unmount cycles!)
        for (let i = 0; i < 5; i += 1) {
            await pageLeak.locator('a.o_tp_hr_sb_leaf:has-text("Bảng chấm công")').first().click();
            await pageLeak.locator('.o_tp_att_sheet_table').waitFor({ timeout: 20000 });
            await pageLeak.locator('a.o_tp_hr_sb_leaf:has-text("Tổng quan chấm công")').first().click();
            await pageLeak.locator('.o_tp_att_ov_kpi').first().waitFor({ timeout: 20000 });
            await pageLeak.waitForTimeout(300);
        }
        const snapAfter5 = await pageLeak.evaluate(() => window.__tpSnap());
        assert.equal(snapAfter5.intervals, snapFirst.intervals, `Interval leak: ${snapFirst.intervals} -> ${snapAfter5.intervals}`);
        assert.equal(snapAfter5.vis, snapFirst.vis, `Visibility listener leak: ${snapFirst.vis} -> ${snapAfter5.vis}`);
        assert.equal(snapAfter5.charts, snapFirst.charts, `Chart instance leak: ${snapFirst.charts} -> ${snapAfter5.charts}`);

        // Also visit real Công của tôi & Nguồn dữ liệu chấm công (shared useAttendanceLive consumers)
        await pageLeak.goto(`${BASE}/app/cham-cong/cua-toi`, { waitUntil: 'domcontentloaded' });
        await pageLeak.locator('.o_tp_att_mine').waitFor({ timeout: 20000 });
        await pageLeak.locator('.o_tp_mine_unlinked, .o_tp_mine_table').first().waitFor({ timeout: 20000 });
        await pageLeak.goto(`${BASE}/app/cham-cong/nguon-du-lieu`, { waitUntil: 'domcontentloaded' });
        await pageLeak.locator('.o_tp_att').first().waitFor({ timeout: 20000 });
        assert.deepEqual(leakErrors, [], `Consumer page errors: ${leakErrors.join(' | ')}`);
        results.push(`Scenario 14, Continuous #7 & shared consumers PASS (intervals=${snapFirst.intervals}->${snapAfter5.intervals}, vis=${snapFirst.vis}->${snapAfter5.vis}, charts=${snapFirst.charts}->${snapAfter5.charts})`);
        await ctxLeak.close();

        console.log('ALL_E2E_SCENARIOS_PASS');
        console.log('RESULTS:', JSON.stringify(results, null, 2));
        console.log('TRACE_SAMPLE:', JSON.stringify(trace.slice(0, 12), null, 2));
    } catch (err) {
        console.error('TRACE_TAIL:', JSON.stringify(trace.slice(-15), null, 2));
        throw err;
    } finally {
        await browser.close();
    }
}

runMainScenarios().catch((err) => {
    console.error('E2E_FAILED:', err);
    process.exitCode = 1;
});
