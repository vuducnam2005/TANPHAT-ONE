// Synthetic HttpCase only: Playwright Chromium E2E verification for HR Virtual Dept + Attendance Leave/Late (DEC-080, Case 23).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/playwright');

async function loginAs(browser, base, testRequestKey, login, password, viewport) {
    const ctx = await browser.newContext({ viewport, locale: 'vi-VN' });
    await ctx.addCookies([{ name: 'test_request_key', value: testRequestKey, url: base }]);
    const page = await ctx.newPage();
    page.setDefaultTimeout(45000);
    await page.goto(`${base}/web/login`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="login"]').fill(login);
    await page.locator('input[name="password"]').fill(password);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL(
        (url) => !url.pathname.includes('/web/login') && !url.pathname.includes('/dang-nhap'),
        { timeout: 30000 }
    );
    await page.locator('.o_web_client').waitFor({ timeout: 20000 });
    return { ctx, page };
}

function attachErrorListeners(page, label, errors) {
    page.on('pageerror', (e) => errors.push(`${label}-pageerror: ${e.message}`));
    page.on('console', (msg) => {
        if (msg.type() === 'error') {
            const txt = msg.text();
            if (!txt.includes('favicon')) {
                errors.push(`${label}-console-error: ${txt}`);
            }
        }
    });
}

async function run() {
    const f = JSON.parse(fs.readFileSync(process.env.TP_HR_ATT_FIXTURE, 'utf8'));
    assert.equal(new URL(f.base).port, '18079');
    fs.mkdirSync(f.output, { recursive: true });

    const browser = await chromium.launch({ headless: true });
    const errors = [];
    const checks = [];

    try {
        // =========================================================================
        // 1. Desktop 1440x900 — System Admin: Virtual Department on /app/nhan-su/phong-ban + F5 reload
        // =========================================================================
        const { ctx: adminCtx, page: adminPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.sysLogin, f.sysPassword, { width: 1440, height: 900 }
        );
        attachErrorListeners(adminPage, 'admin-hr', errors);

        await adminPage.goto(`${f.base}/app/nhan-su/phong-ban`, { waitUntil: 'domcontentloaded' });
        await adminPage.locator(`text=${f.virtualDeptName}`).first().waitFor({ timeout: 30000 });
        const hrBody = await adminPage.locator('.o_content').innerText();
        assert.ok(hrBody.includes(f.virtualDeptName), `Virtual dept not found: ${f.virtualDeptName}`);
        assert.ok(hrBody.includes('Phòng ảo'), 'Expected "Phòng ảo" label/badge on /app/nhan-su/phong-ban');
        await adminPage.screenshot({ path: path.join(f.output, '01-desktop-virtual-department.png') });

        // F5 reload preserves route and virtual department
        await adminPage.reload({ waitUntil: 'domcontentloaded' });
        await adminPage.locator(`text=${f.virtualDeptName}`).first().waitFor({ timeout: 30000 });
        assert.ok(adminPage.url().includes('/app/nhan-su/phong-ban'), `Unexpected URL after F5: ${adminPage.url()}`);
        checks.push('HR /app/nhan-su/phong-ban displays virtual department with "Phòng ảo" and survives F5 reload');
        await adminCtx.close();

        // =========================================================================
        // 2. Desktop 1440x900 — Employee: Công của tôi, Submit Leave & Late, Sidebar RBAC, Filter, F5, Back/Forward, Unified Detail
        // =========================================================================
        const { ctx: empCtx, page: empPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.empLogin, f.empPassword, { width: 1440, height: 900 }
        );
        attachErrorListeners(empPage, 'emp-desktop', errors);

        await empPage.goto(`${f.base}/app/cham-cong/cua-toi`, { waitUntil: 'domcontentloaded' });
        await empPage.locator('.o_tp_att_mine').waitFor({ timeout: 30000 });
        await empPage.locator('.o_tp_mine_actions button:has-text("Xin nghỉ phép")').waitFor();
        await empPage.locator('.o_tp_mine_actions button:has-text("Xin đi muộn")').waitFor();

        // Sidebar RBAC: regular employee MUST see "Đơn của tôi" and MUST NOT see "Cần tôi duyệt"
        const sidebar = empPage.locator('.o_tp_sidebar, .tp_sidebar, nav').first();
        await sidebar.waitFor();
        const sidebarText = await empPage.locator('body').innerText();
        assert.ok(sidebarText.includes('Đơn của tôi'), 'Employee sidebar missing "Đơn của tôi"');
        assert.equal(await empPage.locator('a:has-text("Cần tôi duyệt"), button:has-text("Cần tôi duyệt")').count(), 0,
            'Regular employee must NOT see "Cần tôi duyệt" in Attendance sidebar');
        checks.push('Employee on /app/cham-cong/cua-toi sees Leave/Late actions and hides "Cần tôi duyệt"');

        // 2a. Open "Xin nghỉ phép" dialog, check virtual dept pill + ANY/OR policy + no-quota honesty + empty reason validation
        await empPage.locator('.o_tp_mine_actions button:has-text("Xin nghỉ phép")').click();
        const leaveModal = empPage.locator('.modal:has(.tp_att_req_modal)').last();
        await leaveModal.waitFor();
        await leaveModal.locator('#req_leave_from').waitFor();
        const leaveMetaText = await leaveModal.locator('.tp_att_req_meta_box').innerText();
        assert.ok(leaveMetaText.includes('Phòng ảo'), `Expected virtual dept pill in Leave modal: ${leaveMetaText}`);
        assert.ok(leaveMetaText.includes(f.mgrName), `Expected direct manager name in Leave modal: ${leaveMetaText}`);
        assert.ok(leaveMetaText.includes('Chỉ cần 1 người duyệt là đủ'), 'Missing single-level ANY/OR label in Leave modal');

        // Set deterministic working date
        await leaveModal.locator('#req_leave_from').fill(f.leaveDate);
        await leaveModal.locator('#req_leave_from').dispatchEvent('change');
        await leaveModal.locator('#req_leave_to').fill(f.leaveDate);
        await leaveModal.locator('#req_leave_to').dispatchEvent('change');
        await leaveModal.locator('.tp_att_req_calc_box.is-ok:has-text("1 ngày")').waitFor({ timeout: 15000 });
        const calcText = await leaveModal.locator('.tp_att_req_calc_box').innerText();
        assert.ok(calcText.toLowerCase().includes('chưa thiết lập quỹ'), `Missing honest no-quota note: ${calcText}`);

        // Empty reason triggers InlineErrors
        await leaveModal.locator('.modal-footer button:has-text("Gửi đơn")').click();
        await leaveModal.locator('.tp_validation_summary').waitFor({ timeout: 5000 });

        // Fill valid reason and submit
        await leaveModal.locator('#req_description').fill(f.leaveReason);
        await empPage.screenshot({ path: path.join(f.output, '02-desktop-leave-dialog.png') });
        await leaveModal.locator('.modal-footer button:has-text("Gửi đơn")').click();
        await leaveModal.waitFor({ state: 'hidden', timeout: 20000 });
        checks.push('Leave dialog validates empty reason, shows virtual dept + ANY/OR + honest balance note, and submits cleanly');

        // 2b. Open "Xin đi muộn" dialog, set lateDate + 09:00, verify +30 phút calculation & submit
        await empPage.locator('.o_tp_mine_actions button:has-text("Xin đi muộn")').click();
        const lateModal = empPage.locator('.modal:has(.tp_att_req_modal)').last();
        await lateModal.waitFor();
        await lateModal.locator('#req_late_date').waitFor();
        await lateModal.locator('#req_late_date').fill(f.lateDate);
        await lateModal.locator('#req_late_date').dispatchEvent('change');
        await lateModal.locator('#req_late_expected').selectOption('09');
        await lateModal.locator('.tp-time24-minute').selectOption('00');
        await lateModal.locator('strong:has-text("+30 phút")').waitFor({ timeout: 15000 });
        await lateModal.locator('#req_description').fill(f.lateReason);
        await empPage.screenshot({ path: path.join(f.output, '03-desktop-late-dialog.png') });
        await lateModal.locator('.modal-footer button:has-text("Gửi đơn")').click();
        await lateModal.waitFor({ state: 'hidden', timeout: 20000 });
        checks.push('Late arrival dialog auto-computes +30 phút and submits cleanly');

        // 2c. Open /app/cham-cong/don-cua-toi -> verify both requests, filter, clear filter, F5 reload, open detail & Back/Forward
        await empPage.goto(`${f.base}/app/cham-cong/don-cua-toi`, { waitUntil: 'domcontentloaded' });
        await empPage.locator('.tp_att_req_page').waitFor({ timeout: 30000 });
        await empPage.locator('.tp_att_req_row:has-text("Xin nghỉ phép")').first().waitFor({ timeout: 15000 });
        await empPage.locator('.tp_att_req_row:has-text("Xin đi muộn")').first().waitFor({ timeout: 15000 });

        // Filter by Loại đơn = late_arrival
        const handlerSelect = empPage.locator('.tp_att_req_filter_form select').first();
        await handlerSelect.selectOption('late_arrival');
        await empPage.locator('.tp_att_req_filter_btns button[type="submit"]').click();
        await empPage.locator('.tp_att_req_chip:has-text("Xin đi muộn")').waitFor({ timeout: 10000 });
        await empPage.locator('.tp_att_req_row:has-text("Xin nghỉ phép")').waitFor({ state: 'detached', timeout: 10000 });

        // Clear filter
        await empPage.locator('.tp_att_req_filter_btns button:has-text("Xóa bộ lọc")').click();
        await empPage.locator('.tp_att_req_row:has-text("Xin nghỉ phép")').first().waitFor({ timeout: 10000 });

        // F5 reload preserves /app/cham-cong/don-cua-toi
        await empPage.reload({ waitUntil: 'domcontentloaded' });
        await empPage.locator('.tp_att_req_row:has-text("Xin nghỉ phép")').first().waitFor({ timeout: 20000 });
        assert.ok(empPage.url().includes('/app/cham-cong/don-cua-toi'), `Unexpected URL after F5: ${empPage.url()}`);

        // Open Leave detail (unified single source of truth at /app/de-nghi/ho-so/<id>)
        const leaveRow = empPage.locator('.tp_att_req_row:has-text("Xin nghỉ phép")').first();
        const leaveCode = (await leaveRow.locator('.tp_att_req_code_btn').innerText()).trim();
        await leaveRow.locator('button:has-text("Chi tiết")').click();
        await empPage.waitForURL((url) => url.pathname.includes('/app/de-nghi/ho-so/'), { timeout: 20000 });
        await empPage.locator(`text=${leaveCode}`).first().waitFor({ timeout: 20000 });
        await empPage.screenshot({ path: path.join(f.output, '04-desktop-unified-request-detail.png') });

        // Browser Back & Forward
        await empPage.goBack({ waitUntil: 'domcontentloaded' });
        await empPage.locator('.tp_att_req_page').waitFor({ timeout: 20000 });
        await empPage.goForward({ waitUntil: 'domcontentloaded' });
        await empPage.locator(`text=${leaveCode}`).first().waitFor({ timeout: 20000 });
        checks.push(`Employee /app/cham-cong/don-cua-toi filters, F5 reload, unified detail (${leaveCode}) & Back/Forward passed`);
        await empCtx.close();

        // =========================================================================
        // 3. Mobile 390x844 — Employee: responsive list + modal with 0 horizontal overflow
        // =========================================================================
        const { ctx: mobCtx, page: mobPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.empLogin, f.empPassword, { width: 390, height: 844 }
        );
        attachErrorListeners(mobPage, 'emp-mobile', errors);

        await mobPage.goto(`${f.base}/app/cham-cong/don-cua-toi`, { waitUntil: 'domcontentloaded' });
        await mobPage.locator('.tp_att_req_page').waitFor({ timeout: 30000 });
        await mobPage.locator('.tp_att_req_row').first().waitFor({ timeout: 15000 });
        const pageOverflow = await mobPage.evaluate(() => {
            const wrap = document.querySelector('.tp_att_req_table_wrap');
            const wrapDiff = wrap ? wrap.scrollWidth - wrap.clientWidth : 0;
            return Math.max(document.documentElement.scrollWidth - window.innerWidth, wrapDiff);
        });
        assert.ok(pageOverflow <= 2, `Mobile /app/cham-cong/don-cua-toi horizontal overflow: ${pageOverflow}px`);
        await mobPage.screenshot({ path: path.join(f.output, '05-mobile-att-requests.png') });

        // Open Late modal on mobile and verify 0 overflow
        await mobPage.locator('.tp_att_req_header_actions button:has-text("Xin đi muộn")').click();
        const mobModal = mobPage.locator('.modal:has(.tp_att_req_modal)').last();
        await mobModal.waitFor();
        await mobModal.locator('#req_late_date').waitFor();
        const modalOverflow = await mobModal.evaluate((el) => {
            const c = el.querySelector('.modal-content') || el;
            return c.scrollWidth - c.clientWidth;
        });
        assert.ok(modalOverflow <= 2, `Mobile late modal horizontal overflow: ${modalOverflow}px`);
        await mobModal.locator('.modal-footer button:has-text("Hủy")').click();
        await mobModal.waitFor({ state: 'hidden' });
        checks.push('Mobile 390x844 /app/cham-cong/don-cua-toi & Late modal fit cleanly with 0 horizontal overflow');
        await mobCtx.close();

        // =========================================================================
        // 4. Desktop 1440x900 — Direct Manager approves Leave on /app/cham-cong/can-duyet
        // =========================================================================
        const { ctx: mgrCtx, page: mgrPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.mgrLogin, f.mgrPassword, { width: 1440, height: 900 }
        );
        attachErrorListeners(mgrPage, 'mgr-desktop', errors);

        await mgrPage.goto(`${f.base}/app/cham-cong/can-duyet`, { waitUntil: 'domcontentloaded' });
        await mgrPage.locator('.tp_att_req_page').waitFor({ timeout: 30000 });
        const mgrLeaveRow = mgrPage.locator(`.tp_att_req_row:has-text("${leaveCode}")`).first();
        await mgrLeaveRow.waitFor({ timeout: 15000 });
        await mgrPage.locator('.tp_att_req_row:has-text("Xin đi muộn")').first().waitFor({ timeout: 15000 });

        await mgrLeaveRow.locator('button:has-text("Duyệt")').click();
        const decModal = mgrPage.locator('.modal:has(.tp_att_req_modal)').last();
        await decModal.waitFor();
        await decModal.locator('#tp_att_dec_note').fill('Trưởng phòng ảo đồng ý phê duyệt');
        await decModal.locator('.modal-footer button.btn-success').click();
        await decModal.waitFor({ state: 'hidden', timeout: 20000 });

        // Leave immediately disappears from Manager's "Cần tôi duyệt"
        await mgrPage.locator(`.tp_att_req_row:has-text("${leaveCode}")`).waitFor({ state: 'detached', timeout: 15000 });
        await mgrPage.goto(`${f.base}/app/cham-cong/da-xu-ly`, { waitUntil: 'domcontentloaded' });
        await mgrPage.locator(`.tp_att_req_row:has-text("${leaveCode}")`).first().waitFor({ timeout: 15000 });
        await mgrPage.screenshot({ path: path.join(f.output, '06-desktop-manager-approved-leave.png') });
        checks.push(`Direct Manager approved Leave (${leaveCode}) on /app/cham-cong/can-duyet and sees it in /app/cham-cong/da-xu-ly`);
        await mgrCtx.close();

        // =========================================================================
        // 5. Desktop 1440x900 — System Admin verifies single-level ANY/OR (Leave GONE from queue, visible in Đã xử lý with manager name), approves Late, tests Company Monitor
        // =========================================================================
        const { ctx: adminCtx2, page: adminPage2 } = await loginAs(
            browser, f.base, f.testRequestKey, f.sysLogin, f.sysPassword, { width: 1440, height: 900 }
        );
        attachErrorListeners(adminPage2, 'admin-att', errors);

        await adminPage2.goto(`${f.base}/app/cham-cong/can-duyet`, { waitUntil: 'domcontentloaded' });
        await adminPage2.locator('.tp_att_req_page').waitFor({ timeout: 30000 });
        const adminLateRow = adminPage2.locator(`.tp_att_req_row:has-text("${f.empName}"):has-text("Xin đi muộn")`).first();
        await adminLateRow.waitFor({ timeout: 15000 });
        assert.equal(await adminPage2.locator(`.tp_att_req_row:has-text("${leaveCode}")`).count(), 0,
            `Single-level ANY/OR violated: Leave ${leaveCode} already approved by Manager still appears in System Admin queue!`);

        // Approve Late request as System Admin
        await adminLateRow.locator('button:has-text("Duyệt")').click();
        const adminDec = adminPage2.locator('.modal:has(.tp_att_req_modal)').last();
        await adminDec.waitFor();
        await adminDec.locator('#tp_att_dec_note').fill('Admin hệ thống đồng ý đi muộn');
        await adminDec.locator('.modal-footer button.btn-success').click();
        await adminDec.waitFor({ state: 'hidden', timeout: 20000 });

        // Check /app/cham-cong/da-xu-ly: Leave shows "Đã được <mgrName> phê duyệt" (peer visibility) & Company Monitor toggle works
        await adminPage2.goto(`${f.base}/app/cham-cong/da-xu-ly`, { waitUntil: 'domcontentloaded' });
        await adminPage2.locator('.tp_att_req_page').waitFor({ timeout: 30000 });
        const peerLeaveRow = adminPage2.locator(`.tp_att_req_row:has-text("${leaveCode}")`).first();
        await peerLeaveRow.waitFor({ timeout: 15000 });
        const peerRowText = await peerLeaveRow.innerText();
        assert.ok(peerRowText.includes(f.mgrName), `Peer System Admin should see approver name ${f.mgrName} in row: ${peerRowText}`);

        // Toggle Company-Wide Monitor
        const monitorBtn = adminPage2.locator('button:has-text("Giám sát toàn công ty (Admin hệ thống)")');
        await monitorBtn.waitFor();
        await monitorBtn.click();
        await adminPage2.locator('h1:has-text("Giám sát đơn toàn công ty")').waitFor({ timeout: 15000 });
        await adminPage2.locator(`.tp_att_req_row:has-text("${leaveCode}")`).first().waitFor({ timeout: 15000 });
        await adminPage2.screenshot({ path: path.join(f.output, '07-desktop-sysadmin-any-or-and-monitor.png') });
        checks.push('System Admin verified single-level ANY/OR (Leave gone from queue, peer sees Manager approval), approved Late & tested Company Monitor');
        await adminCtx2.close();

        assert.deepEqual(errors, [], `Browser errors encountered: ${errors.join(' | ')}`);
        console.log('PLAYWRIGHT_PASS:', JSON.stringify(checks, null, 2));
    } catch (err) {
        if (errors.length) {
            console.error('CAPTURED_BROWSER_ERRORS:', errors.join('\n'));
        }
        throw err;
    } finally {
        await browser.close();
    }
}

run().catch((err) => {
    console.error(err);
    process.exit(1);
});
