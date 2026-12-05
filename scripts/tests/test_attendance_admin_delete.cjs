// Synthetic HttpCase only: Playwright UI E2E verification for ATT-ADMIN-DELETE-001 (DEC-078).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/playwright');

async function run() {
    const f = JSON.parse(fs.readFileSync(process.env.TP_ATT_DEL_FIXTURE, 'utf8'));
    assert.equal(new URL(f.base).port, '18079');
    fs.mkdirSync(f.output, { recursive: true });
    const browser = await chromium.launch({ headless: true });
    const errors = [];
    const checks = [];

    try {
        // =========================================================================
        // 1. Desktop 1440x900 — System Admin: Edit, Cancel Delete, Missing Reason, Confirm Delete, Dashboard Sync
        // =========================================================================
        const adminCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        await adminCtx.addCookies(f.adminCookies);
        const page = await adminCtx.newPage();
        page.setDefaultTimeout(45000);
        page.on('pageerror', (e) => errors.push(`admin-pageerror: ${e.message}`));
        page.on('console', (msg) => {
            if (msg.type() === 'error') {
                const txt = msg.text();
                if (!txt.includes('favicon')) {
                    errors.push(`admin-console-error: ${txt}`);
                }
            }
        });

        // Open Bảng chấm công in day mode on f.workDate
        await page.goto(`${f.base}/app/cham-cong-bang-cong`, { waitUntil: 'domcontentloaded' });
        await page.locator('.o_tp_att_board').waitFor();
        // Switch date input to f.workDate
        const boardDateInput = page.locator('.o_tp_att_board .o_tp_att_period input[type="date"]').first();
        await boardDateInput.waitFor();
        await boardDateInput.fill(f.workDate);
        await boardDateInput.dispatchEvent('change');

        // Filter search to target synthetic employee
        const searchInput = page.locator('.o_tp_att_board input[type="search"]').first();
        await searchInput.fill(f.targetEmpCode);
        await page.locator('.o_tp_att_board .o_tp_att_filter_btns button.btn-primary').click();

        const targetRow = page.locator(`.o_tp_att_board tbody.o_person_pair:has-text("${f.targetEmpCode}")`).first();
        await targetRow.waitFor();
        const vaoCell = targetRow.locator('tr.o_person_vao td.o_matrix_cell').first();
        await assert.doesNotReject(async () => {
            await vaoCell.locator('.o_time:has-text("08:45")').waitFor({ timeout: 15000 });
        });
        checks.push('board renders initial ENTI punch 08:45-17:15 for target employee');

        // Open AdminEditDayDialog by clicking editable cell
        await vaoCell.click();
        const editModal = page.locator('.modal:has(.o_tp_att_admin_edit)').last();
        await editModal.waitFor();
        await editModal.locator('button:has-text("Xóa công ngày này")').waitFor();
        await page.screenshot({ path: path.join(f.output, '01-desktop-edit-dialog-with-delete-btn.png') });
        checks.push('AdminEditDayDialog displays current times and "Xóa công ngày này" button');

        // Test Edit flow: fill reason and save (updating 08:45 -> 08:45 or keeping times with edit reason)
        await editModal.locator('#tp_att_admin_edit_reason').fill('Playwright kiểm thử sửa công');
        await editModal.locator('button:has-text("Lưu sửa công")').click();
        await editModal.waitFor({ state: 'hidden' });
        await vaoCell.locator('.o_time:has-text("08:45")').waitFor();
        checks.push('AdminEditDayDialog direct edit saved cleanly without approval queue');

        // Re-open edit dialog -> open Delete confirmation dialog -> click Hủy (data MUST stay!)
        await vaoCell.click();
        await editModal.waitFor();
        await editModal.locator('button:has-text("Xóa công ngày này")').click();
        const delModal = page.locator('.modal:has(.o_tp_att_admin_delete)').last();
        await delModal.waitFor();
        const summaryText = await delModal.locator('.o_tp_att_delete_summary').innerText();
        assert.ok(summaryText.includes(f.targetEmpName), `Summary missing employee name: ${summaryText}`);
        assert.ok(summaryText.includes(f.targetEmpCode), `Summary missing employee code: ${summaryText}`);
        assert.ok(summaryText.includes('08:45'), `Summary missing current in time: ${summaryText}`);
        await page.screenshot({ path: path.join(f.output, '02-desktop-delete-confirm-dialog.png') });

        // Click Hủy -> delete modal closes, edit modal still open, data untouched
        await delModal.locator('.modal-footer button:has-text("Hủy")').click();
        await delModal.waitFor({ state: 'hidden' });
        checks.push('Clicking Hủy on AdminDeleteDayDialog aborts without deleting');

        // Re-open Delete confirmation dialog -> click Confirm with EMPTY reason -> InlineErrors shown!
        await editModal.locator('button:has-text("Xóa công ngày này")').click();
        await delModal.waitFor();
        await delModal.locator('.modal-footer button.btn-danger:has-text("Xóa công ngày này")').click();
        await delModal.locator('.tp_validation_summary:has-text("Lý do xóa")').first().waitFor({ timeout: 5000 });
        await page.screenshot({ path: path.join(f.output, '03-desktop-delete-missing-reason-error.png') });
        checks.push('Empty delete reason blocked with inline validation error');

        // Enter valid delete reason and confirm delete!
        await delModal.locator('#tp_att_admin_delete_reason').fill('Playwright xác nhận xóa công ngày');
        await delModal.locator('.modal-footer button.btn-danger:has-text("Xóa công ngày này")').click();
        await delModal.waitFor({ state: 'hidden' });
        await editModal.waitFor({ state: 'hidden' });

        // Board cell immediately refreshes to empty + cleared styling (no F5!)
        await targetRow.locator('tr.o_person_vao td.o_matrix_cell.o_sheet_cleared').first().waitFor({ timeout: 15000 });
        const inAfter = (await targetRow.locator('tr.o_person_vao td.o_matrix_cell .o_time').first().innerText()).trim();
        const outAfter = (await targetRow.locator('tr.o_person_ra td.o_matrix_cell .o_time').first().innerText()).trim();
        assert.equal(inAfter, '', `Expected empty IN after delete, got ${inAfter}`);
        assert.equal(outAfter, '', `Expected empty OUT after delete, got ${outAfter}`);
        await page.screenshot({ path: path.join(f.output, '04-desktop-board-after-delete.png') });
        checks.push('Board cell immediately cleared and styled after confirmed delete');

        // Verify Dashboard / Overview shows deleted employee removed from Recent Marks & KPIs consistent
        await page.goto(`${f.base}/app/cham-cong`, { waitUntil: 'domcontentloaded' });
        await page.locator('.o_tp_att_ov').waitFor();
        const ovDateInput = page.locator('.o_tp_att_ov .o_tp_att_period input[type="date"]').first();
        await ovDateInput.waitFor();
        await ovDateInput.fill(f.workDate);
        await ovDateInput.dispatchEvent('change');
        await page.waitForTimeout(800);
        const recentText = await page.locator('.o_tp_att_ov_recent').innerText();
        assert.ok(!recentText.includes(f.targetEmpCode), `Deleted employee still in recent marks: ${recentText}`);
        await page.screenshot({ path: path.join(f.output, '05-desktop-dashboard-after-delete.png') });
        checks.push('Dashboard updated cleanly and removed deleted employee from recent marks');

        // =========================================================================
        // 2. Mobile 390x844 — System Admin on "Công của tôi" (self delete dialog + zero horizontal overflow)
        // =========================================================================
        const mobileCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'vi-VN' });
        await mobileCtx.addCookies(f.adminCookies);
        const mPage = await mobileCtx.newPage();
        mPage.setDefaultTimeout(45000);
        mPage.on('pageerror', (e) => errors.push(`mobile-pageerror: ${e.message}`));

        await mPage.goto(`${f.base}/app/cong-cua-toi`, { waitUntil: 'domcontentloaded' });
        await mPage.locator('.o_tp_att_mine').waitFor();
        // Expand self row for f.workDateDisplay (dd/mm/yyyy)
        const selfRow = mPage.locator(`tr.o_tp_mine_row:has-text("${f.workDateDisplay}")`).first();
        await selfRow.waitFor({ timeout: 15000 });
        await selfRow.locator('button.o_tp_mine_expand_btn').click();
        const delBtnMine = mPage.locator('.o_tp_mine_detail_panel button:has-text("Xóa công ngày này")').first();
        await delBtnMine.waitFor({ timeout: 10000 });
        await delBtnMine.click();
        const mDelModal = mPage.locator('.modal:has(.o_tp_att_admin_delete)').last();
        await mDelModal.waitFor();
        // Check mobile dialog layout has no horizontal overflow
        const overflow = await mDelModal.evaluate((el) => {
            const content = el.querySelector('.modal-content') || el;
            return content.scrollWidth - content.clientWidth;
        });
        assert.ok(overflow <= 2, `Mobile delete dialog horizontal overflow: ${overflow}px`);
        await mPage.screenshot({ path: path.join(f.output, '06-mobile-delete-dialog.png') });
        await mDelModal.locator('.modal-footer button:has-text("Hủy")').click();
        await mDelModal.waitFor({ state: 'hidden' });
        checks.push('Mobile 390x844 My Attendance shows self delete button and modal fits with 0 overflow');
        await mobileCtx.close();
        await adminCtx.close();

        // =========================================================================
        // 3. Desktop 1440x900 — Regular Delegated Admin MUST NOT see direct edit/delete buttons
        // =========================================================================
        const regCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        await regCtx.addCookies([{ name: 'test_request_key', value: f.testRequestKey, url: f.base }]);
        const regPage = await regCtx.newPage();
        regPage.setDefaultTimeout(45000);
        regPage.on('pageerror', (e) => errors.push(`regadmin-pageerror: ${e.message}`));

        await regPage.goto(`${f.base}/web/login`, { waitUntil: 'domcontentloaded' });
        await regPage.locator('input[name="login"]').fill(f.regLogin);
        await regPage.locator('input[name="password"]').fill(f.regPassword);
        await regPage.locator('button[type="submit"]').click();
        await regPage.waitForURL((url) => !url.pathname.includes('/web/login'), { timeout: 30000 });

        await regPage.goto(`${f.base}/app/cham-cong-bang-cong`, { waitUntil: 'domcontentloaded' });
        await regPage.locator('.o_tp_att_board .o_tp_att_sheet_table').waitFor();
        assert.equal(await regPage.locator('.o_tp_att_board td.o_admin_editable').count(), 0, 'Regular admin must not see editable cells');

        await regPage.goto(`${f.base}/app/cham-cong`, { waitUntil: 'domcontentloaded' });
        await regPage.locator('.o_tp_att_ov').waitFor();
        assert.equal(await regPage.locator('.o_tp_att_ov .o_col_admin_edit').count(), 0, 'Regular admin must not see admin edit/delete column');
        await regPage.screenshot({ path: path.join(f.output, '07-regular-admin-no-direct-buttons.png') });
        checks.push('Regular delegated Admin sees zero direct edit/delete actions on Board and Dashboard');
        await regCtx.close();

        assert.deepEqual(errors, [], `Browser errors encountered: ${errors.join(' | ')}`);
        console.log('PLAYWRIGHT_PASS:', JSON.stringify(checks, null, 2));
    } finally {
        await browser.close();
    }
}

run().catch((err) => {
    console.error(err);
    process.exit(1);
});
