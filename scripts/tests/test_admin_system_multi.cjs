// Synthetic HttpCase only: Playwright UI verification for DEC-076 multi-System-Admin delegation and self-attendance edit.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/playwright');

async function handleIdentityCheckIfPrompted(page, password) {
    const pwdInput = page.locator('.modal [name="password"] input, .modal input[type="password"]').first();
    const usePasswordBtn = page.locator('.modal button[name="action_use_password"]');
    // Give dialog a moment to appear if identity check is required.
    try {
        await page.locator('.modal button#password_confirm, .modal button[name="action_use_password"]').first().waitFor({ timeout: 3000 });
    } catch {
        return false;
    }
    if (await usePasswordBtn.isVisible().catch(() => false)) {
        await usePasswordBtn.click();
        await pwdInput.waitFor({ timeout: 5000 });
    }
    if (await pwdInput.isVisible().catch(() => false)) {
        await pwdInput.fill(password);
        await page.locator('.modal button#password_confirm, .modal button[name="run_check"]').first().click();
        return true;
    }
    return false;
}

async function run() {
    const f = JSON.parse(fs.readFileSync(process.env.TP_ADMIN_MULTI_FIXTURE, 'utf8'));
    assert.equal(new URL(f.base).port, '18079');
    fs.mkdirSync(f.output, { recursive: true });
    const browser = await chromium.launch({ headless: true });
    const errors = [];
    const checks = [];

    try {
        // 1. Supreme Admin promotes synthetic candidate to Admin hệ thống via UI wizard.
        const supremeCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        await supremeCtx.addCookies(f.supremeCookies);
        const page = await supremeCtx.newPage();
        page.setDefaultTimeout(45000);
        page.on('pageerror', (e) => errors.push(`supreme: ${e.message}`));

        await page.goto(`${f.base}/app/action-tp_hr_workspace.action_employees/${f.candidateEmpId}`, { waitUntil: 'domcontentloaded' });
        await page.locator('.o_form_view').waitFor();
        await page.locator('[role="tab"][name="page_account"]').click();
        await page.locator('.o_tp_admin_delegation').waitFor();

        const deptBefore = await page.locator('.o_form_view [name="department_id"]').first().innerText().catch(() => '');
        const jobBefore = await page.locator('.o_form_view [name="job_id"]').first().innerText().catch(() => '');

        await page.getByRole('button', { name: 'Cấp / Thay đổi quyền quản trị', exact: true }).click();
        const wizard = page.locator('.modal:has([name="scope_preview"])').last();
        await wizard.waitFor();

        // Neither Admin nor Admin hệ thống may be pre-selected.
        const checkedCount = await wizard.locator('[name="grant_choice"] input[type="radio"]:checked').count();
        assert.equal(checkedCount, 0, 'Wizard must not pre-select any admin level');
        assert.ok((await wizard.locator('[name="grant_choice"]').innerText()).includes('Admin hệ thống'));
        assert.ok((await wizard.locator('[name="grant_choice"]').innerText()).includes('Admin'));
        await page.screenshot({ path: path.join(f.output, '01-wizard-unselected.png') });
        checks.push('wizard opens with neither Admin nor Admin hệ thống pre-selected');

        await wizard.locator('[name="grant_choice"] label:has-text("Admin hệ thống")').first().click();
        await wizard.locator('[name="reason"] textarea, [name="reason"] input').first().fill('Synthetic promote to System Admin via UI');
        await wizard.locator('[name="reason"] textarea, [name="reason"] input').first().blur();
        await page.waitForTimeout(300);

        const previewText = await wizard.locator('[name="scope_preview"]').innerText();
        assert.ok(previewText.includes('Admin hệ thống'), `Preview missing new tier: ${previewText}`);
        assert.ok(previewText.includes('Người dùng thông thường'), `Preview missing previous tier: ${previewText}`);
        await page.screenshot({ path: path.join(f.output, '02-wizard-preview-system-admin.png') });

        await wizard.locator('button[name="action_apply"]').click();
        const prompted = await handleIdentityCheckIfPrompted(page, f.supremePassword);
        if (prompted) {
            await page.screenshot({ path: path.join(f.output, '03-after-identity-check.png') }).catch(() => {});
        }
        await wizard.waitFor({ state: 'hidden' });

        await page.locator('[name="tp_admin_level"]:has-text("Admin hệ thống")').waitFor();
        const deptAfter = await page.locator('.o_form_view [name="department_id"]').first().innerText().catch(() => '');
        const jobAfter = await page.locator('.o_form_view [name="job_id"]').first().innerText().catch(() => '');
        assert.equal(deptAfter, deptBefore, 'Department must remain untouched');
        assert.equal(jobAfter, jobBefore, 'Job title must remain untouched');
        await page.screenshot({ path: path.join(f.output, '04-employee-system-admin-badge.png') });
        checks.push('supreme promoted candidate to Admin hệ thống without changing department/job');

        // Verify audit ledger history view renders the grant row.
        await page.goto(`${f.base}/app/action-tp_admin_delegation.action_tp_admin_delegation_history`, { waitUntil: 'domcontentloaded' });
        await page.locator('.o_list_view').waitFor();
        await page.locator(`.o_data_row:has-text("${f.candidateEmpName}")`).first().waitFor();
        checks.push('delegation history list shows newly promoted System Admin');
        await supremeCtx.close();

        // 2. Newly promoted Granted System Admin logs in fresh via /web/login and exercises peer delegation + Supreme protection + self attendance edit.
        const sysCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        await sysCtx.addCookies([
            { name: 'test_request_key', value: f.testRequestKey, url: f.base },
        ]);
        const sysPage = await sysCtx.newPage();
        sysPage.setDefaultTimeout(45000);
        sysPage.on('pageerror', (e) => errors.push(`newSys: ${e.message}`));
        await sysPage.goto(`${f.base}/web/login`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('input[name="login"]').fill(f.newSysLogin);
        await sysPage.locator('input[name="password"]').fill(f.newSysPassword);
        await Promise.all([
            sysPage.waitForURL((u) => !u.pathname.includes('/web/login')),
            sysPage.locator('button[type="submit"]').click(),
        ]);

        // 2a. Grant regular Admin to peer employee and check mobile layout.
        await sysPage.goto(`${f.base}/app/action-tp_hr_workspace.action_employees/${f.peerEmpId}`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_form_view').waitFor();
        await sysPage.locator('[role="tab"][name="page_account"]').click();
        await sysPage.getByRole('button', { name: 'Cấp / Thay đổi quyền quản trị', exact: true }).click();
        const peerWizard = sysPage.locator('.modal:has([name="scope_preview"])').last();
        await peerWizard.waitFor();
        assert.equal(await peerWizard.locator('[name="grant_choice"] input[type="radio"]:checked').count(), 0);
        await peerWizard.locator('[name="grant_choice"] label', { hasText: /^Admin\s*—/ }).first().click();
        await peerWizard.locator('[name="reason"] textarea, [name="reason"] input').first().fill('Synthetic new System Admin delegates Admin');
        await peerWizard.locator('button[name="action_apply"]').click();
        await handleIdentityCheckIfPrompted(sysPage, f.newSysPassword);
        await peerWizard.waitFor({ state: 'hidden' });
        await sysPage.locator('[name="tp_admin_level"]').filter({ hasText: /^Admin$/ }).waitFor();
        checks.push('new Granted System Admin can grant regular Admin to peer');

        // Mobile viewport check on manage wizard (load page at mobile 390x844 as a mobile browser would).
        await sysPage.setViewportSize({ width: 390, height: 844 });
        await sysPage.goto(`${f.base}/app/action-tp_hr_workspace.action_employees/${f.peerEmpId}`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_form_view').waitFor();
        await sysPage.locator('[role="tab"][name="page_account"]').click();
        await sysPage.getByRole('button', { name: 'Cấp / Thay đổi quyền quản trị', exact: true }).click();
        const mobWizard = sysPage.locator('.modal:has([name="scope_preview"])').last();
        await mobWizard.waitFor();
        await mobWizard.evaluate((el) => Promise.all(
            el.getAnimations({ subtree: true }).map((a) => a.finished.catch(() => {})),
        ));
        assert.ok((await mobWizard.locator('[name="manage_choice"]').innerText()).includes('Thu hồi quyền quản trị'));
        const mobMetrics = await mobWizard.evaluate((el) => {
            const dlg = el.querySelector('.modal-dialog');
            const cnt = el.querySelector('.modal-content');
            return {
                modal: el.getBoundingClientRect().toJSON(),
                dialog: dlg ? dlg.getBoundingClientRect().toJSON() : null,
                content: cnt ? cnt.getBoundingClientRect().toJSON() : null,
                scrollX: window.scrollX,
                scrollW: document.documentElement.scrollWidth,
                innerW: window.innerWidth,
            };
        });
        assert.ok(
            mobMetrics.dialog && mobMetrics.content
            && mobMetrics.content.x >= 0 && mobMetrics.content.right <= 390.5
            && mobMetrics.scrollW <= mobMetrics.innerW + 2,
            `Mobile dialog metrics overflow: ${JSON.stringify(mobMetrics)}`,
        );
        await sysPage.screenshot({ path: path.join(f.output, '05-mobile-manage-wizard.png') });
        await mobWizard.getByRole('button', { name: 'Hủy', exact: true }).click();
        await mobWizard.waitFor({ state: 'hidden' });
        checks.push('mobile manage wizard fits cleanly without horizontal overflow');

        // 2b. Verify Supreme System Admin is protected from Granted System Admin in UI.
        await sysPage.setViewportSize({ width: 1440, height: 900 });
        await sysPage.goto(`${f.base}/app/action-tp_hr_workspace.action_employees/${f.supremeEmpId}`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_form_view').waitFor();
        await sysPage.locator('[role="tab"][name="page_account"]').click();
        await sysPage.locator('.o_tp_admin_delegation').waitFor();
        for (const forbiddenBtn of ['Cấp / Thay đổi quyền quản trị', 'Thu hồi quyền quản trị', 'Đổi tên đăng nhập', 'Đặt lại mật khẩu', 'Khóa / mở tài khoản']) {
            assert.equal(await sysPage.getByRole('button', { name: forbiddenBtn, exact: true }).count(), 0, `Supreme Admin button leaked: ${forbiddenBtn}`);
        }
        checks.push('Supreme Admin buttons completely hidden from Granted System Admin');

        // 2c. Verify Granted System Admin can directly edit THEIR OWN attendance in Công của tôi.
        await sysPage.goto(`${f.base}/app/cong-cua-toi`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_tp_att_mine table tbody tr.o_tp_mine_row').first().waitFor();
        // Pick an editable past day (not future; prefer non-today so 08:30-17:30 is strictly past).
        let targetRow = sysPage.locator('tr.o_tp_mine_row:not(.o_is_future):not(.o_is_today)').first();
        let targetIn = ['08', '30', '00'];
        let targetOut = ['17', '30', '00'];
        if ((await targetRow.count()) === 0) {
            targetRow = sysPage.locator('tr.o_tp_mine_row:not(.o_is_future)').first();
            targetIn = ['00', '05', '00'];
            targetOut = ['00', '10', '00'];
        }
        await targetRow.locator('td.o_col_expand button, button').last().click();
        const editBtn = sysPage.locator('.o_tp_mine_detail_row button:has-text("Sửa chấm công")').first();
        await editBtn.waitFor();
        await editBtn.click();

        const attDialog = sysPage.locator('.modal:has(.o_tp_att_admin_edit)').last();
        await attDialog.waitFor();
        await attDialog.locator('.o_form_label, #tp_att_admin_edit_reason').first().waitFor().catch(() => {});
        const inGroup = attDialog.locator('#tp_att_admin_edit_in').locator('..');
        await inGroup.locator('select.tp-time24-hour').selectOption(targetIn[0]);
        await inGroup.locator('select.tp-time24-minute').selectOption(targetIn[1]);
        await inGroup.locator('select.tp-time24-second').selectOption(targetIn[2]);

        const outModeBtn = attDialog.locator('.o_tp_att_out_modes button:has-text("Nhập giờ ra")');
        if (await outModeBtn.isVisible().catch(() => false)) {
            await outModeBtn.click();
        }
        const outGroup = attDialog.locator('#tp_att_admin_edit_out').locator('..');
        await outGroup.locator('select.tp-time24-hour').selectOption(targetOut[0]);
        await outGroup.locator('select.tp-time24-minute').selectOption(targetOut[1]);
        await outGroup.locator('select.tp-time24-second').selectOption(targetOut[2]);

        await attDialog.locator('#tp_att_admin_edit_reason').fill('Synthetic Granted System Admin self direct edit');
        await sysPage.screenshot({ path: path.join(f.output, '06-new-sysadmin-self-edit-dialog.png') });
        await attDialog.getByRole('button', { name: 'Lưu sửa công', exact: true }).click();
        await attDialog.waitFor({ state: 'hidden' });
        await sysPage.locator(`tr.o_tp_mine_row:has-text("${targetIn[0]}:${targetIn[1]}")`).waitFor();
        await sysPage.screenshot({ path: path.join(f.output, '07-new-sysadmin-self-edit-saved.png') });
        checks.push('Granted System Admin edited own attendance directly via Công của tôi');

        await sysCtx.close();
        assert.deepEqual(errors, [], `Browser errors: ${errors.join('; ')}`);
        console.log(JSON.stringify({ ok: true, checks }));
    } finally {
        await browser.close();
    }
}

run().catch((err) => {
    console.error(err);
    process.exit(1);
});
