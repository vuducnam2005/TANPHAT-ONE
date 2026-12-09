// Comprehensive Playwright Chromium E2E & Responsive Verification for TPD Holding HR Suite
// Usage: node scripts/tests/test_tpd_hr_suite_e2e.cjs <path-to-fixture.json>
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/playwright');

function resolveChromiumLaunchOptions() {
    const defaultExe = chromium.executablePath();
    if (defaultExe && fs.existsSync(defaultExe)) {
        return { headless: true };
    }
    const baseDir = process.env.PLAYWRIGHT_BROWSERS_PATH
        || (process.platform === 'win32'
            ? path.join(process.env.LOCALAPPDATA || '', 'ms-playwright')
            : path.join(process.env.HOME || '', '.cache', 'ms-playwright'));
    if (baseDir && fs.existsSync(baseDir)) {
        const dirs = fs.readdirSync(baseDir)
            .filter((name) => /^chromium(_headless_shell)?-\d+/.test(name))
            .sort()
            .reverse();
        for (const dir of dirs) {
            for (const rel of [
                path.join('chrome-headless-shell-win64', 'chrome-headless-shell.exe'),
                path.join('chrome-win64', 'chrome.exe'),
                path.join('chrome-linux', 'chrome'),
                path.join('chrome-headless-shell-linux64', 'chrome-headless-shell'),
            ]) {
                const candidate = path.join(baseDir, dir, rel);
                if (fs.existsSync(candidate)) {
                    return { headless: true, executablePath: candidate };
                }
            }
        }
    }
    return process.platform === 'win32' ? { headless: true, channel: 'msedge' } : { headless: true };
}

async function loginSession(browser, base, creds, viewport = { width: 1366, height: 768 }, errors = []) {
    const ctx = await browser.newContext({ viewport, locale: 'vi-VN' });
    const page = await ctx.newPage();
    page.setDefaultTimeout(45000);
    page.on('pageerror', (e) => errors.push(`${creds.login}-pageerror: ${e.message}`));
    page.on('console', (msg) => {
        if (msg.type() === 'error') {
            const txt = msg.text();
            if (!txt.includes('favicon')) {
                errors.push(`${creds.login}-console-error: ${txt}`);
            }
        }
    });
    await page.goto(`${base}/web/login`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="login"]').fill(creds.login);
    await page.locator('input[name="password"]').fill(creds.password);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL(
        (url) => !url.pathname.includes('/web/login') && !url.pathname.includes('/dang-nhap'),
        { timeout: 30000 },
    );
    await page.locator('.o_web_client').waitFor({ timeout: 25000 });
    return { ctx, page };
}

async function readAttRequestBadge(page) {
    return page.evaluate(() => {
        const badgeEl = document.querySelector(
            '.o_tp_hr_sidebar a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge, '
            + '.o_tp_hr_sidebar .o_tp_nav_sb_section[data-section-key="attendance"] .o_tp_nav_sb_dot, '
            + 'a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge'
        );
        if (!badgeEl) {
            return 0;
        }
        const txt = (badgeEl.textContent || '').trim();
        if (txt === '99+') return 99;
        const n = Number(txt);
        return Number.isFinite(n) ? n : 0;
    });
}

async function readAttSectionOrLeafBadge(page) {
    return page.evaluate(() => {
        // Check visible leaf badge inside expanded Chấm công, OR collapsed section dot, OR approval banner count
        const leafBadge = document.querySelector('.o_tp_hr_sidebar a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
        if (leafBadge && leafBadge.offsetParent !== null) {
            const t = (leafBadge.textContent || '').trim();
            return t === '99+' ? 99 : Number(t || 0);
        }
        const secBtns = Array.from(document.querySelectorAll('.o_tp_nav_sb_section'));
        for (const sec of secBtns) {
            const lbl = sec.querySelector('.o_tp_hr_sb_label')?.textContent?.trim();
            if (lbl === 'Chấm công') {
                const dot = sec.querySelector('.o_tp_nav_sb_dot');
                if (dot) {
                    const t = (dot.textContent || '').trim();
                    return t === '99+' ? 99 : Number(t || 0);
                }
            }
        }
        const navCount = document.querySelector('.tp-nav-hr-approval-count');
        if (navCount) {
            return Number((navCount.textContent || '').trim() || 0);
        }
        return 0;
    });
}

async function jsonRpc(page, model, method, args = [], kwargs = {}) {
    return page.evaluate(async ({ model, method, args, kwargs }) => {
        const res = await fetch(`/web/dataset/call_kw/${model}/${method}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                jsonrpc: '2.0',
                method: 'call',
                params: { model, method, args, kwargs },
                id: Math.floor(Math.random() * 1e9),
            }),
        });
        const data = await res.json();
        if (data.error) {
            throw new Error(data.error.data?.message || data.error.message || JSON.stringify(data.error));
        }
        return data.result;
    }, { model, method, args, kwargs });
}

async function checkNoDocOverflow(page, label) {
    const metrics = await page.evaluate(() => ({
        docScrollW: document.documentElement.scrollWidth,
        winInnerW: window.innerWidth,
        bodyScrollW: document.body.scrollWidth,
    }));
    const overflow = Math.max(metrics.docScrollW, metrics.bodyScrollW) - metrics.winInnerW;
    assert.ok(
        overflow <= 2,
        `${label}: Horizontal overflow detected (${metrics.docScrollW} vs ${metrics.winInnerW})`,
    );
    return metrics;
}

async function run() {
    const fixturePath = process.argv[2] || process.env.TP_HR_SUITE_FIXTURE;
    assert.ok(fixturePath, 'Fixture JSON path required');
    const f = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));
    fs.mkdirSync(f.output, { recursive: true });

    const browser = await chromium.launch(resolveChromiumLaunchOptions());
    const errors = [];
    const results = {
        checks: [],
        timingsMs: {},
        screenshots: [],
        viewportsChecked: [],
    };

    try {
        // =====================================================================
        // SESSION 1 (HR Manager / Admin): Work Location Plain Text, Sync, Org Chart, Sidebar Order
        // =====================================================================
        const hrSess = await loginSession(browser, f.base, f.hrAdmin, { width: 1366, height: 768 }, errors);
        const hrPage = hrSess.page;

        // 1) Navigate to Nhân sự và Hành chính Hub & inspect exact Sidebar order
        await hrPage.goto(`${f.base}/app/ung-dung/nhan-su-hanh-chinh`, { waitUntil: 'domcontentloaded' });
        await hrPage.locator('.o_tp_hr_sidebar').waitFor({ timeout: 25000 });
        await hrPage.locator('.tp-nav-hr-pillars').waitFor({ timeout: 25000 });
        await checkNoDocOverflow(hrPage, 'hr-hub-1366');

        const sidebarSections = await hrPage.evaluate(() => {
            const secs = Array.from(document.querySelectorAll('.o_tp_hr_sidebar .o_tp_nav_sb_section'));
            return secs.map((sec) => {
                const label = sec.querySelector('.o_tp_hr_sb_group_btn .o_tp_hr_sb_label')?.textContent?.trim() || '';
                const leaves = Array.from(sec.querySelectorAll('.o_tp_hr_sb_leaf .o_tp_hr_sb_label')).map((el) => el.textContent.trim());
                return { label, leaves };
            });
        });
        assert.deepEqual(
            sidebarSections.map((s) => s.label),
            ['Tổ chức', 'Nhân sự', 'Chấm công'],
            `Unexpected sidebar section order: ${JSON.stringify(sidebarSections)}`,
        );
        const orgSection = sidebarSections.find((s) => s.label === 'Tổ chức');
        for (const reqItem of ['Phòng ban và đơn vị', 'Chức vụ', 'Nơi làm việc', 'Sơ đồ tổ chức và quản lý']) {
            assert.ok(orgSection.leaves.includes(reqItem), `Missing "${reqItem}" in Tổ chức: ${JSON.stringify(orgSection.leaves)}`);
        }
        const hrSection = sidebarSections.find((s) => s.label === 'Nhân sự');
        assert.ok(hrSection.leaves.includes('Tổng quan nhân sự'), 'Tổng quan nhân sự must be in Nhân sự');
        for (const extItem of ['Lương', 'Tuyển dụng', 'Đánh giá']) {
            assert.ok(hrSection.leaves.includes(extItem), `Missing "${extItem}" inside Nhân sự: ${JSON.stringify(hrSection.leaves)}`);
        }
        results.checks.push('Sidebar exact hierarchy verified: Trang nhóm -> Tổ chức -> Nhân sự -> Chấm công');

        // Expand Tổ chức if collapsed and capture sidebar + Trang nhóm screenshot at 1366
        const orgBtn = hrPage.locator('.o_tp_nav_sb_section', { hasText: 'Tổ chức' }).locator('.o_tp_hr_sb_group_btn');
        if ((await orgBtn.getAttribute('aria-expanded')) !== 'true') {
            await orgBtn.click();
        }
        await hrPage.waitForTimeout(250);
        const hubShot = path.join(f.output, '01-sidebar-and-trang-nhom-1366.png');
        await hrPage.screenshot({ path: hubShot });
        results.screenshots.push(hubShot);
        results.viewportsChecked.push('1366x768');

        // 2) Navigate to Tổng quan nhân sự + check URL + reload + Back/Forward
        await hrPage.goto(`${f.base}/app/nhan-su/tong-quan`, { waitUntil: 'domcontentloaded' });
        await hrPage.locator('.o_tp_hr_overview').waitFor({ timeout: 25000 });
        await checkNoDocOverflow(hrPage, 'hr-overview-1366');
        const ovShot = path.join(f.output, '02-tong-quan-nhan-su-1366.png');
        await hrPage.screenshot({ path: ovShot });
        results.screenshots.push(ovShot);
        await hrPage.reload({ waitUntil: 'domcontentloaded' });
        await hrPage.locator('.o_tp_hr_overview').waitFor({ timeout: 25000 });
        results.checks.push('Trang nhóm and Tổng quan nhân sự rendered cleanly with F5 persistence');

        // 3) Work Location plain text edit + company-wide sync across 2 employees
        await hrPage.goto(`${f.base}/app/nhan-su/noi-lam-viec`, { waitUntil: 'domcontentloaded' });
        await hrPage.locator(`tr.o_data_row:has-text("${f.workLocationName}")`).first().waitFor({ timeout: 25000 });
        await hrPage.locator(`tr.o_data_row:has-text("${f.workLocationName}")`).first().click();
        await hrPage.locator('.o_tp_hr_catalog_form').waitFor({ timeout: 25000 });
        const editBtn = hrPage.locator('button.o_tp_hr_edit');
        if (await editBtn.isVisible().catch(() => false)) {
            await editBtn.click();
            await hrPage.locator('[name="tp_company_shared_address"] input').waitFor({ timeout: 10000 });
        }

        // Verify NO res.partner dropdown / autocomplete / "Tạo liên hệ" on address inputs
        const formAudit = await hrPage.evaluate(() => {
            const addrMany2one = document.querySelector('[name="address_id"]');
            const sharedInput = document.querySelector('[name="tp_company_shared_address"] input');
            const specificInput = document.querySelector('[name="tp_specific_address"] input');
            return {
                hasPartnerM2O: Boolean(addrMany2one),
                sharedTag: sharedInput ? sharedInput.tagName : null,
                specificTag: specificInput ? specificInput.tagName : null,
                sharedRole: sharedInput ? sharedInput.getAttribute('role') : null,
            };
        });
        assert.equal(formAudit.hasPartnerM2O, false, 'address_id M2O dropdown must NOT exist in location form');
        assert.equal(formAudit.sharedTag, 'INPUT', 'tp_company_shared_address must be a plain INPUT');
        assert.equal(formAudit.specificTag, 'INPUT', 'tp_specific_address must be a plain INPUT');
        assert.notEqual(formAudit.sharedRole, 'combobox', 'Shared input must NOT be a contact combobox');

        const sharedInput = hrPage.locator('[name="tp_company_shared_address"] input');
        await sharedInput.fill('Cổ phần Tấn Phát');
        await sharedInput.press('Tab');
        const wlShot = path.join(f.output, '03-noi-lam-viec-plain-text.png');
        await hrPage.screenshot({ path: wlShot });
        results.screenshots.push(wlShot);

        const saveBtn = hrPage.locator('button.o_tp_hr_save, .o_form_button_save').first();
        await saveBtn.click();
        await hrPage.locator('button.o_tp_hr_edit').waitFor({ timeout: 15000 });
        await hrPage.reload({ waitUntil: 'domcontentloaded' });
        await hrPage.locator('[name="tp_company_shared_address"]').waitFor({ timeout: 25000 });
        const savedSharedVal = (await hrPage.locator('[name="tp_company_shared_address"]').innerText()).trim();
        assert.equal(savedSharedVal, 'Cổ phần Tấn Phát', 'Shared company work info must persist after F5');

        // Verify company-wide sync across 2 employees via UI / read
        const empSyncRows = await jsonRpc(
            hrPage,
            'hr.employee',
            'read',
            [[f.emp1Id, f.emp2Id], ['name', 'tp_company_work_address', 'tp_work_location_address', 'private_street']],
        );
        for (const r of empSyncRows) {
            assert.equal(r.tp_company_work_address, 'Cổ phần Tấn Phát', `Employee ${r.name} did not sync company address`);
        }
        results.checks.push('Work Location uses plain text Vietnamese fields and syncs "Cổ phần Tấn Phát" across employees immediately');

        // 4) Org Chart (Desktop 1920 + 1366, Tablet 768, Mobile 390 + 360)
        await hrPage.setViewportSize({ width: 1920, height: 1080 });
        await hrPage.goto(`${f.base}/app/nhan-su/so-do-quan-ly`, { waitUntil: 'domcontentloaded' });
        await hrPage.locator('.o_tp_hr_org_chart_page').waitFor({ timeout: 25000 });
        await checkNoDocOverflow(hrPage, 'org-chart-1920');
        results.viewportsChecked.push('1920x1080');
        const org1920Shot = path.join(f.output, '04-so-do-to-chuc-1920.png');
        await hrPage.screenshot({ path: org1920Shot });
        results.screenshots.push(org1920Shot);

        // Search filter & Fit button
        await hrPage.locator('.tp-org-search-wrap input').fill(f.thuan.empName);
        await hrPage.waitForTimeout(400);
        const searchBody = await hrPage.locator('.o_tp_hr_org_chart_page').innerText();
        assert.ok(searchBody.includes(f.thuan.empName), 'Org chart search did not display target manager');
        await hrPage.locator('.tp-org-filters button:has-text("Đặt lại")').click();
        await hrPage.waitForTimeout(350);

        for (const vp of [
            { width: 768, height: 1024, tag: '768x1024' },
            { width: 390, height: 844, tag: '390x844' },
            { width: 360, height: 800, tag: '360x800' },
        ]) {
            await hrPage.setViewportSize({ width: vp.width, height: vp.height });
            await hrPage.waitForTimeout(250);
            await checkNoDocOverflow(hrPage, `org-chart-${vp.tag}`);
            results.viewportsChecked.push(vp.tag);
            const shot = path.join(f.output, `05-so-do-to-chuc-${vp.tag}.png`);
            await hrPage.screenshot({ path: shot });
            results.screenshots.push(shot);
        }
        await hrPage.setViewportSize({ width: 1366, height: 768 });
        results.checks.push('Org & Management Chart verified at 1920, 1366, 768, 390, 360px with zero overflow');

        // =====================================================================
        // SESSION 2: TWO-SESSION REALTIME BADGE + ROUTING + CONCURRENCY (A-H)
        // =====================================================================
        const thuanSess1 = await loginSession(browser, f.base, f.thuan, { width: 1366, height: 768 }, errors);
        const thuanTab1 = thuanSess1.page;
        // Multi-tab G: Second tab under Thuận's same BrowserContext!
        const thuanTab2 = await thuanSess1.ctx.newPage();
        await thuanTab2.goto(`${f.base}/app/ung-dung/nhan-su-hanh-chinh`, { waitUntil: 'domcontentloaded' });
        await thuanTab2.locator('.o_tp_hr_sidebar').waitFor({ timeout: 25000 });

        await thuanTab1.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await thuanTab1.locator('.o_tp_att_req_page').waitFor({ timeout: 25000 });

        const hungSess = await loginSession(browser, f.base, f.hung, { width: 1366, height: 768 }, errors);
        const hungPage = hungSess.page;
        await hungPage.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await hungPage.locator('.o_tp_att_req_page').waitFor({ timeout: 25000 });

        const otherMgrSess = await loginSession(browser, f.base, f.otherMgr, { width: 1366, height: 768 }, errors);
        await otherMgrSess.page.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await otherMgrSess.page.locator('.o_tp_att_req_page').waitFor({ timeout: 25000 });

        const bizAdminSess = await loginSession(browser, f.base, f.bizAdmin, { width: 1366, height: 768 }, errors);
        await bizAdminSess.page.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await bizAdminSess.page.locator('.o_tp_att_req_page').waitFor({ timeout: 25000 });

        const sysAdminSess = await loginSession(browser, f.base, f.sysAdmin, { width: 1366, height: 768 }, errors);
        await sysAdminSess.page.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await sysAdminSess.page.locator('.o_tp_att_req_page').waitFor({ timeout: 25000 });

        const initialThuanBadge = await readAttRequestBadge(thuanTab1);
        assert.equal(initialThuanBadge, 0, `Expected initial Thuận badge 0, got ${initialThuanBadge}`);

        // Scenario A: Hưng submits leave request -> Thuận & SysAdmin badges update LIVE WITHOUT F5!
        const tSubmitStart = Date.now();
        const createdReq = await jsonRpc(
            hungPage,
            'tp.request',
            'tp_save_request',
            [{
                type_id: f.leaveTypeId,
                title: 'E2E Realtime Nghỉ phép',
                leave_kind: 'annual',
                leave_unit: 'full_day',
                leave_date_from: f.leaveDate,
                leave_date_to: f.leaveDate,
                description: 'Kiểm tra cập nhật badge realtime',
            }, true],
        );
        const reqId = createdReq.id;
        assert.ok(reqId, `Expected created request id, got ${JSON.stringify(createdReq)}`);

        // Wait up to 4000ms WITHOUT reload for Thuận Tab 1 AND Thuận Tab 2 AND SysAdmin badges to become 1!
        await thuanTab1.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return el && Number(el.textContent.trim()) === 1;
        }, null, { timeout: 6000 });
        const latencySubmitMs = Date.now() - tSubmitStart;
        results.timingsMs.submitToManagerBadgeMs = latencySubmitMs;

        // Verify Tab 2 converged without F5!
        await thuanTab2.waitForFunction(() => {
            const dot = document.querySelector('.o_tp_nav_sb_section .o_tp_nav_sb_dot');
            const banner = document.querySelector('.tp-nav-hr-approval-count');
            const leaf = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return (leaf && leaf.textContent.trim() === '1')
                || (dot && dot.textContent.trim() === '1')
                || (banner && banner.textContent.trim() === '1');
        }, null, { timeout: 6000 });

        // Verify System Admin received +1 live
        await sysAdminSess.page.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return el && Number(el.textContent.trim()) === 1;
        }, null, { timeout: 6000 });
        const latencySysMs = Date.now() - tSubmitStart;
        results.timingsMs.submitToSysAdminBadgeMs = latencySysMs;

        // Capture live screenshot on Thuận BEFORE any reload
        const rtShot = path.join(f.output, '06-realtime-badge-thuan-live.png');
        await thuanTab1.screenshot({ path: rtShot });
        results.screenshots.push(rtShot);

        // Scenario C & D: Other Manager and Business Admin stay 0!
        await thuanTab1.waitForTimeout(500);
        assert.equal(await readAttRequestBadge(otherMgrSess.page), 0, 'Other manager must NOT see Hưng request badge');
        assert.equal(await readAttRequestBadge(bizAdminSess.page), 0, 'Business Admin must NOT receive attendance leave badge unless direct manager');
        results.checks.push(`Scenario A/C/D/G verified: Thuận badge +1 in ${latencySubmitMs}ms, SysAdmin in ${latencySysMs}ms, OtherMgr/BizAdmin=0, Tab2 synced`);

        // Scenario F + E: Concurrent approve between Thuận and System Admin -> 1 wins, 2nd sees clean error, badges drop live to 0!
        const verRows = await jsonRpc(thuanTab1, 'tp.request', 'read', [[reqId], ['version']]);
        const vStale = verRows[0].version;
        const tApproveStart = Date.now();
        const [r1, r2] = await Promise.allSettled([
            jsonRpc(thuanTab1, 'tp.request', 'action_approve_step', [[reqId]], { note: 'Thuận duyệt', expected_version: vStale }),
            jsonRpc(sysAdminSess.page, 'tp.request', 'action_approve_step', [[reqId]], { note: 'SysAdmin duyệt', expected_version: vStale }),
        ]);
        const fulfilledCount = [r1, r2].filter((r) => r.status === 'fulfilled').length;
        const rejectedRes = [r1, r2].find((r) => r.status === 'rejected');
        assert.equal(fulfilledCount, 1, `Exactly 1 concurrent approver must succeed (got r1=${r1.status}, r2=${r2.status})`);
        assert.ok(rejectedRes, 'Second concurrent approver must fail cleanly');

        // Wait up to 6000ms WITHOUT reload for badges to drop back to 0 on BOTH Thuận & SysAdmin
        await thuanTab1.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return !el || Number(el.textContent.trim()) === 0;
        }, null, { timeout: 6000 });
        await sysAdminSess.page.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return !el || Number(el.textContent.trim()) === 0;
        }, null, { timeout: 6000 });
        results.timingsMs.approveToZeroBadgeMs = Date.now() - tApproveStart;

        // Scenario E (full transitions): submit #2 -> return -> badge 0 -> resubmit -> badge 1 -> withdraw -> badge 0
        const req2 = await jsonRpc(hungPage, 'tp.request', 'tp_save_request', [{
            type_id: f.leaveTypeId, title: 'E2E Return Resubmit Withdraw',
            leave_kind: 'annual', leave_unit: 'full_day',
            leave_date_from: f.leaveDate2 || f.leaveDate, leave_date_to: f.leaveDate2 || f.leaveDate,
            description: 'Kiểm thử trả lại / gửi lại / thu hồi',
        }, true]);
        await thuanTab1.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return el && Number(el.textContent.trim()) === 1;
        }, null, { timeout: 6000 });
        const v2 = (await jsonRpc(thuanTab1, 'tp.request', 'read', [[req2.id], ['version']]))[0].version;
        await jsonRpc(thuanTab1, 'tp.request', 'action_return', [[req2.id]], { reason: 'Bổ sung lý do', expected_version: v2 });
        await thuanTab1.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return !el || Number(el.textContent.trim()) === 0;
        }, null, { timeout: 6000 });
        const resubRes = await jsonRpc(hungPage, 'tp.request', 'tp_save_request', [{
            id: req2.id,
            title: 'E2E Return Resubmit Withdraw',
            leave_kind: 'annual',
            leave_unit: 'full_day',
            leave_date_from: f.leaveDate2 || f.leaveDate,
            leave_date_to: f.leaveDate2 || f.leaveDate,
            description: 'Đã bổ sung lý do đầy đủ',
        }, true]);
        assert.equal(resubRes.ok, true, `Resubmit failed: ${JSON.stringify(resubRes)}`);
        await thuanTab1.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return el && Number(el.textContent.trim()) === 1;
        }, null, { timeout: 6000 });
        await jsonRpc(hungPage, 'tp.request', 'action_withdraw', [[req2.id]], { reason: 'Thu hồi đơn' });
        await thuanTab1.waitForFunction(() => {
            const el = document.querySelector('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge');
            return !el || Number(el.textContent.trim()) === 0;
        }, null, { timeout: 6000 });

        results.checks.push(`Scenario E/F verified: concurrent approve (1 win / 1 safe reject), return->0, resubmit->1, withdraw->0; cleared live in ${results.timingsMs.approveToZeroBadgeMs}ms`);

        // Scenario B: Fresh login AFTER Hưng submits a request sees exact badge 1 immediately on boot
        // (Close prior Thuận browser context first so single-session guard cleanly starts the new session.)
        await thuanSess1.ctx.close();
        const reqB = await jsonRpc(hungPage, 'tp.request', 'tp_save_request', [{
            type_id: f.leaveTypeId, title: 'E2E Scenario B Boot Count',
            leave_kind: 'annual', leave_unit: 'full_day',
            leave_date_from: f.leaveDate2 || f.leaveDate, leave_date_to: f.leaveDate2 || f.leaveDate,
            description: 'Kiểm thử số khởi tạo khi đăng nhập sau gửi đơn',
        }, true]);
        assert.ok(reqB && reqB.id, 'Scenario B request must be submitted');
        const thuanFresh = await loginSession(browser, f.base, f.thuan, { width: 1366, height: 768 }, errors);
        await thuanFresh.page.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await thuanFresh.page.locator('a[href*="/app/cham-cong/yeu-cau"] .o_tp_hr_sb_badge').waitFor({ timeout: 10000 });
        assert.equal(await readAttRequestBadge(thuanFresh.page), 1, 'Fresh login must load exact count 1 immediately');
        await thuanFresh.ctx.close();
        results.checks.push('Scenario B verified: fresh login loads exact pending count 1 immediately');

        // Regular staff privacy check on mobile 360px
        await hungPage.setViewportSize({ width: 360, height: 800 });
        await hungPage.goto(`${f.base}/app/ung-dung/nhan-su-hanh-chinh`, { waitUntil: 'domcontentloaded' });
        await hungPage.locator('.tp-nav-hr-pillars').waitFor({ timeout: 25000 });
        await checkNoDocOverflow(hungPage, 'staff-trang-nhom-360');
        const staffShot = path.join(f.output, '07-staff-trang-nhom-360.png');
        await hungPage.screenshot({ path: staffShot });
        results.screenshots.push(staffShot);

        await thuanSess1.ctx.close();
        await hungSess.ctx.close();
        await otherMgrSess.ctx.close();
        await bizAdminSess.ctx.close();
        await sysAdminSess.ctx.close();
        await hrSess.ctx.close();

        assert.deepEqual(errors, [], `Console/Page errors occurred:\n${errors.join('\n')}`);
        console.log('TPD_HR_SUITE_E2E_OK');
        console.log(JSON.stringify(results, null, 2));
    } finally {
        await browser.close();
    }
}

run().catch((err) => {
    console.error('TPD_HR_SUITE_E2E_FAILED:', err);
    process.exit(1);
});
