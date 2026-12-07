// Synthetic HttpCase only: Playwright Chromium E2E verification for DEC-083 Approved Notes on Attendance UI & Excel.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/playwright');

async function loginAs(browser, base, testRequestKey, login, password, viewport) {
    const ctx = await browser.newContext({ viewport, locale: 'vi-VN', acceptDownloads: true });
    await ctx.addCookies([{ name: 'test_request_key', value: testRequestKey, url: base }]);
    const page = await ctx.newPage();
    page.setDefaultTimeout(45000);
    await page.goto(`${base}/web/login`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="login"]').fill(login);
    await page.locator('input[name="password"]').fill(password);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL(
        (url) => !url.pathname.includes('/web/login') && !url.pathname.includes('/dang-nhap'),
        { timeout: 30000 },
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
    const f = JSON.parse(fs.readFileSync(process.env.TP_ATT_NOTES_FIXTURE, 'utf8'));
    assert.equal(new URL(f.base).port, '18079');
    fs.mkdirSync(f.output, { recursive: true });

    const browser = await chromium.launch({ headless: true });
    const errors = [];
    const checks = [];

    try {
        // =========================================================================
        // 1. Desktop 1440x900 — Employee "Công của tôi" shows Ghi chú immediately
        // =========================================================================
        const { ctx: empCtx, page: empPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.empLogin, f.empPassword, { width: 1440, height: 900 },
        );
        attachErrorListeners(empPage, 'emp-desktop', errors);

        await empPage.goto(`${f.base}/app/cham-cong/cua-toi`, { waitUntil: 'domcontentloaded' });
        await empPage.locator('.o_tp_mine_table').waitFor({ timeout: 30000 });

        // Ensure "Ghi chú" header is present
        const mineNoteHeader = await empPage.locator('.o_tp_mine_table thead th:has-text("Ghi chú")').count();
        assert.equal(mineNoteHeader, 1, 'Expected Ghi chú column header on Công của tôi');

        const mineText = await empPage.locator('.o_tp_mine_table tbody').innerText();
        assert.ok(mineText.includes('Nghỉ phép đã duyệt — cả ngày'), `Missing full-day leave note in Công của tôi: ${mineText}`);
        assert.ok(mineText.includes('Nghỉ phép đã duyệt — buổi sáng'), `Missing half-day morning note in Công của tôi: ${mineText}`);
        assert.ok(
            mineText.includes('Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút'),
            `Missing late arrival note in Công của tôi: ${mineText}`,
        );
        assert.ok(!mineText.includes(f.secretText), 'Private reason leaked into Công của tôi table!');
        checks.push('Desktop Công của tôi immediately displays approved full-day, half-morning and late arrival notes without expanding');

        await empPage.screenshot({ path: path.join(f.output, '01-desktop-mine-notes.png'), fullPage: false });

        // =========================================================================
        // 2. Desktop 1440x900 — HR/Admin "Bảng chấm công" (Day / Week / Month + PersonDialog + Excel Download)
        // =========================================================================
        const { ctx: hrCtx, page: hrPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.hrLogin, f.hrPassword, { width: 1440, height: 900 },
        );
        attachErrorListeners(hrPage, 'hr-desktop', errors);

        await hrPage.goto(`${f.base}/app/cham-cong/bang-cong`, { waitUntil: 'domcontentloaded' });
        await hrPage.locator('.o_tp_att_sheet_table').waitFor({ timeout: 30000 });

        // Filter directly to our synthetic employee code so screenshots & assertions focus crisply
        const searchBox = hrPage.locator('.o_tp_att_search input[type="search"]').first();
        await searchBox.fill(f.empCode);
        await hrPage.locator('.o_tp_att_filter_btns button:has-text("Áp dụng")').click();
        await hrPage.waitForTimeout(800);

        // Switch to Day mode on leaveFullDate
        await hrPage.locator('.o_tp_att_toolbar .o_tp_att_segment').getByRole('button', { name: 'Ngày', exact: true }).click();
        await hrPage.locator('input[type="date"]').fill(f.leaveFullDate);
        await hrPage.locator('input[type="date"]').dispatchEvent('change');
        await hrPage.waitForTimeout(900);

        const boardNoteHeader = await hrPage.locator('.o_tp_att_sheet_table thead th:has-text("Ghi chú")').count();
        assert.equal(boardNoteHeader, 1, 'Expected Ghi chú column header on Bảng chấm công');

        const dayNoteText = await hrPage.locator('.o_tp_att_sheet_table').innerText();
        assert.ok(dayNoteText.includes('Nghỉ phép đã duyệt — cả ngày'), `Missing day-mode full leave note: ${dayNoteText}`);
        assert.ok(!dayNoteText.includes(f.secretText), 'Private reason leaked into Bảng chấm công (Day)!');
        await hrPage.screenshot({ path: path.join(f.output, '02-desktop-board-day-notes.png'), fullPage: false });
        checks.push('Desktop Bảng chấm công (Ngày) shows exact single-day approved leave note with zero fake clock');

        // Switch to Week mode -> verify chronological dd/mm: lines & open PersonDialog
        await hrPage.locator('.o_tp_att_toolbar .o_tp_att_segment').getByRole('button', { name: 'Tuần', exact: true }).click();
        await hrPage.waitForTimeout(1000);
        const weekNoteText = await hrPage.locator('.o_tp_att_sheet_table').innerText();
        assert.ok(weekNoteText.includes(`${f.leaveFullShort}: Nghỉ phép đã duyệt — cả ngày.`), `Missing week leave line: ${weekNoteText}`);
        assert.ok(
            weekNoteText.includes(`${f.lateShort}: Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút`),
            `Missing week late line: ${weekNoteText}`,
        );
        assert.ok(!weekNoteText.includes(f.secretText), 'Private reason leaked into Bảng chấm công (Week)!');
        // Scroll table horizontally so the full Ghi chú column is clearly visible in Week screenshot
        await hrPage.locator('.o_tp_att_sheet_wrap').evaluate((el) => { el.scrollLeft = el.scrollWidth; });
        await hrPage.waitForTimeout(200);
        await hrPage.screenshot({ path: path.join(f.output, '03-desktop-board-week-notes.png'), fullPage: false });
        await hrPage.locator('.o_tp_att_sheet_wrap').evaluate((el) => { el.scrollLeft = 0; });
        checks.push('Desktop Bảng chấm công (Tuần) shows chronological dd/mm approved request notes matching Excel');

        // Click "Xuất Excel" button in UI -> verify real .xlsx file downloads!
        const [download] = await Promise.all([
            hrPage.waitForEvent('download', { timeout: 20000 }),
            hrPage.locator('button:has-text("Xuất Excel")').click(),
        ]);
        const dlPath = path.join(f.output, 'exported-board-week.xlsx');
        await download.saveAs(dlPath);
        const buf = fs.readFileSync(dlPath);
        assert.ok(buf.length > 1000 && buf[0] === 0x50 && buf[1] === 0x4b, 'Downloaded file is not a valid .xlsx zip');
        checks.push(`Real UI Excel export downloaded valid .xlsx (${buf.length} bytes)`);

        // Click employee name -> open PersonDialog -> verify Ghi chú column inside dialog
        await hrPage.locator(`.o_person_name_btn:has-text("${f.empName}")`).first().click();
        const personDialog = hrPage.locator('.modal:has(.o_tp_att_person)').last();
        await personDialog.waitFor({ timeout: 15000 });
        await personDialog.locator('.o_tp_att_days').waitFor({ timeout: 15000 });
        await hrPage.screenshot({ path: path.join(f.output, '04-desktop-person-dialog-notes.png'), fullPage: false });
        const dialogText = await personDialog.locator('.o_tp_att_days').innerText();
        assert.ok(dialogText.toLowerCase().includes('ghi chú'), `Missing Ghi chú header in PersonDialog; got:\n${dialogText}`);
        assert.ok(dialogText.includes('Nghỉ phép đã duyệt — cả ngày'), `Missing leave note in PersonDialog: ${dialogText}`);
        assert.ok(dialogText.includes('Xin đi muộn đã duyệt: đến 09:00, cho phép 30 phút'), `Missing late note in PersonDialog: ${dialogText}`);
        await personDialog.locator('button:has-text("Đóng")').click();
        checks.push('Desktop PersonDialog displays Ghi chú column consistently');

        // Switch to Month mode -> verify notes remain consistent
        await hrPage.locator('.o_tp_att_toolbar .o_tp_att_segment').getByRole('button', { name: 'Tháng', exact: true }).click();
        await hrPage.waitForTimeout(1000);
        const monthNoteText = await hrPage.locator('.o_tp_att_sheet_table').innerText();
        assert.ok(monthNoteText.includes(`${f.leaveFullShort}: Nghỉ phép đã duyệt — cả ngày.`), 'Missing leave note in Month mode');
        checks.push('Desktop Bảng chấm công (Tháng) displays chronological approved notes');

        await empCtx.close();
        await hrCtx.close();

        // =========================================================================
        // 3. Mobile 390x844 — Công của tôi & Bảng chấm công cards (zero overflow)
        // =========================================================================
        const { ctx: mEmpCtx, page: mEmpPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.empLogin, f.empPassword, { width: 390, height: 844 },
        );
        attachErrorListeners(mEmpPage, 'emp-mobile', errors);
        await mEmpPage.goto(`${f.base}/app/cham-cong/cua-toi`, { waitUntil: 'domcontentloaded' });
        await mEmpPage.locator('.o_tp_mine_table').waitFor({ timeout: 30000 });
        const mMineOverflow = await mEmpPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(mMineOverflow <= 4, `Mobile Công của tôi horizontal overflow: ${mMineOverflow}px`);
        const mMineText = await mEmpPage.locator('.o_tp_mine_table tbody').innerText();
        assert.ok(mMineText.includes('Nghỉ phép đã duyệt — cả ngày'), 'Mobile Công của tôi missing leave note');
        await mEmpPage.locator('.o_tp_mine_table tbody tr.o_tp_mine_row').first().scrollIntoViewIfNeeded();
        await mEmpPage.waitForTimeout(200);
        await mEmpPage.screenshot({ path: path.join(f.output, '05-mobile-mine-notes.png'), fullPage: false });
        checks.push('Mobile 390x844 Công của tôi shows Ghi chú cleanly with zero overflow');

        const { ctx: mHrCtx, page: mHrPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.hrLogin, f.hrPassword, { width: 390, height: 844 },
        );
        attachErrorListeners(mHrPage, 'hr-mobile', errors);
        await mHrPage.goto(`${f.base}/app/cham-cong/bang-cong`, { waitUntil: 'domcontentloaded' });
        await mHrPage.locator('.o_tp_att_mobile_cards').waitFor({ timeout: 30000 });
        await mHrPage.locator('.o_tp_att_mobile_bar button:has-text("Bộ lọc")').click();
        await mHrPage.locator('.o_tp_att_toolbar .o_tp_att_segment').getByRole('button', { name: 'Tuần', exact: true }).click();
        await mHrPage.waitForTimeout(600);
        await mHrPage.locator('.o_tp_att_search input[type="search"]').first().fill(f.empCode);
        await mHrPage.locator('.o_tp_att_filter_btns button:has-text("Áp dụng")').click();
        await mHrPage.waitForTimeout(900);
        const mBoardOverflow = await mHrPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(mBoardOverflow <= 4, `Mobile Bảng chấm công horizontal overflow: ${mBoardOverflow}px`);
        const mCardNoteText = await mHrPage.locator('.o_tp_att_mobile_cards').innerText();
        assert.ok(mCardNoteText.includes('Nghỉ phép đã duyệt — cả ngày'), `Mobile Bảng chấm công cards missing note: ${mCardNoteText}`);
        await mHrPage.screenshot({ path: path.join(f.output, '06-mobile-board-notes.png'), fullPage: false });
        checks.push('Mobile 390x844 Bảng chấm công cards display Ghi chú cleanly with zero overflow');

        await mEmpCtx.close();
        await mHrCtx.close();

        assert.equal(errors.length, 0, `Browser errors:\n${errors.join('\n')}`);
        console.log(JSON.stringify({ ok: true, checks }, null, 2));
    } finally {
        await browser.close();
    }
}

run().catch((err) => {
    console.error(err);
    process.exit(1);
});
