// Synthetic HttpCase only: Playwright Chromium E2E verification for DEC-081 Unified Attendance "Yêu cầu" Hub.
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

async function inspectResponsiveLayout(page, expectCardMode, label) {
    return page.evaluate(({ expectCardMode: cardExpected, label: tag }) => {
        const pageEl = document.querySelector('.o_tp_att_req_page');
        const wrap = document.querySelector('.o_tp_att_table_wrap');
        const table = document.querySelector('.o_tp_att_table');
        const thead = table ? table.querySelector('thead') : null;
        const firstRow = table ? table.querySelector('tbody tr.o_tp_att_row') : null;
        const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
        const pageOverflow = pageEl ? pageEl.scrollWidth - pageEl.clientWidth : 0;
        const wrapHOverflow = wrap ? wrap.scrollWidth - wrap.clientWidth : 0;
        const wrapVOverflow = wrap ? wrap.scrollHeight - wrap.clientHeight : 0;
        const pageRect = pageEl ? pageEl.getBoundingClientRect() : null;
        const wrapRect = wrap ? wrap.getBoundingClientRect() : null;
        const theadDisplay = thead ? getComputedStyle(thead).display : '';
        const rowDisplay = firstRow ? getComputedStyle(firstRow).display : '';
        const actionCell = firstRow ? firstRow.querySelector('td.o_tp_att_row_actions') : null;
        const actionCellDisplay = actionCell ? getComputedStyle(actionCell).display : '';

        const clippedItems = [];
        if (wrapRect) {
            if (!cardExpected && thead) {
                for (const th of thead.querySelectorAll('th')) {
                    const r = th.getBoundingClientRect();
                    if (r.width === 0 && r.height === 0) continue;
                    if (r.right > wrapRect.right + 1.5 || r.left < wrapRect.left - 1.5) {
                        clippedItems.push(`th(${th.innerText.trim()}): [${r.left.toFixed(1)}, ${r.right.toFixed(1)}] vs wrap [${wrapRect.left.toFixed(1)}, ${wrapRect.right.toFixed(1)}]`);
                    }
                }
            }
            for (const btn of document.querySelectorAll('.o_tp_att_row_actions_inner button')) {
                const r = btn.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) {
                    clippedItems.push(`btn-zero(${btn.innerText.trim()})`);
                    continue;
                }
                if (r.right > wrapRect.right + 1.5 || r.left < wrapRect.left - 1.5) {
                    clippedItems.push(`btn(${btn.innerText.trim()}): [${r.left.toFixed(1)}, ${r.right.toFixed(1)}] vs wrap [${wrapRect.left.toFixed(1)}, ${wrapRect.right.toFixed(1)}]`);
                }
            }
        }
        return {
            tag,
            innerWidth: window.innerWidth,
            innerHeight: window.innerHeight,
            pageWidth: pageRect ? Math.round(pageRect.width) : 0,
            docOverflow,
            pageOverflow,
            wrapHOverflow,
            wrapVOverflow,
            theadDisplay,
            rowDisplay,
            actionCellDisplay,
            clippedItems,
        };
    }, { expectCardMode, label });
}

function assertResponsiveMetrics(m, { expectCardMode, expectRowDisplay, minPageWidth = 0 }) {
    assert.ok(m.docOverflow <= 1, `${m.tag}: document overflowed horizontally by ${m.docOverflow}px`);
    assert.ok(m.pageOverflow <= 1, `${m.tag}: .o_tp_att_req_page overflowed horizontally by ${m.pageOverflow}px`);
    assert.ok(m.wrapHOverflow <= 1, `${m.tag}: .o_tp_att_table_wrap overflowed horizontally by ${m.wrapHOverflow}px`);
    if (expectCardMode) {
        assert.equal(m.theadDisplay, 'none', `${m.tag}: expected card mode with hidden thead, got ${m.theadDisplay}`);
        if (expectRowDisplay) {
            assert.equal(m.rowDisplay, expectRowDisplay, `${m.tag}: expected row display ${expectRowDisplay}, got ${m.rowDisplay}`);
        }
    } else {
        assert.notEqual(m.theadDisplay, 'none', `${m.tag}: expected full desktop table thead, got display:none`);
        assert.equal(m.actionCellDisplay, 'table-cell', `${m.tag}: expected td.o_tp_att_row_actions display:table-cell, got ${m.actionCellDisplay}`);
        assert.ok(m.wrapVOverflow <= 2, `${m.tag}: unexpected nested vertical scrollbar on .o_tp_att_table_wrap (${m.wrapVOverflow}px)`);
    }
    if (minPageWidth > 0) {
        assert.ok(m.pageWidth >= minPageWidth, `${m.tag}: expected full-frame width >= ${minPageWidth}px, got ${m.pageWidth}px`);
    }
    assert.deepEqual(m.clippedItems, [], `${m.tag}: clipped headers/buttons detected: ${m.clippedItems.join('; ')}`);
}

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

async function run() {
    const f = JSON.parse(fs.readFileSync(process.env.TP_ATT_HUB_FIXTURE, 'utf8'));
    assert.equal(new URL(f.base).port, '18079');
    fs.mkdirSync(f.output, { recursive: true });

    const browser = await chromium.launch(resolveChromiumLaunchOptions());
    const errors = [];
    const checks = [];
    let earlyCode = '';
    let earlyReqId = 0;
    let uploadedAttachmentUrl = '';

    try {
        // =========================================================================
        // 1. Desktop 1440x900 — Employee: Single Sidebar Entry, 2-step Modal (3 groups / 8 types),
        //    Early Leave submit + Attachment upload, DEC-044 filter, In-Context Detail + F5 + Back/Forward
        // =========================================================================
        const { ctx: empCtx, page: empPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.empLogin, f.empPassword, { width: 1440, height: 900 },
        );
        attachErrorListeners(empPage, 'emp-desktop', errors);

        await empPage.goto(`${f.base}/app/cham-cong/cua-toi`, { waitUntil: 'domcontentloaded' });
        await empPage.locator('.o_tp_att_mine').waitFor({ timeout: 30000 });
        await empPage.locator('.o_tp_mine_actions button:has-text("Tạo yêu cầu")').waitFor({ timeout: 15000 });

        // Sidebar MUST have ONE leaf "Yêu cầu" and MUST NOT show legacy separate leaves
        const sb = empPage.locator('.o_tp_hr_sidebar').first();
        await sb.waitFor({ timeout: 15000 });
        const sbYeuCauCount = await sb.locator('a.o_tp_hr_sb_leaf:has-text("Yêu cầu")').count();
        assert.equal(sbYeuCauCount, 1, `Expected exactly 1 "Yêu cầu" leaf in sidebar, got ${sbYeuCauCount}`);
        assert.equal(await sb.locator('a.o_tp_hr_sb_leaf:has-text("Đơn của tôi")').count(), 0, 'Legacy leaf "Đơn của tôi" still in sidebar');
        assert.equal(await sb.locator('a.o_tp_hr_sb_leaf:has-text("Cần tôi duyệt")').count(), 0, 'Legacy leaf "Cần tôi duyệt" still in sidebar');
        assert.equal(await sb.locator('a.o_tp_hr_sb_leaf:has-text("Đã xử lý")').count(), 0, 'Legacy leaf "Đã xử lý" still in sidebar');

        // Navigate via single sidebar entry -> /app/cham-cong/yeu-cau
        await sb.locator('a.o_tp_hr_sb_leaf:has-text("Yêu cầu")').click();
        await empPage.locator('.o_tp_att_req_page').waitFor({ timeout: 30000 });
        await empPage.waitForURL((url) => url.pathname.includes('/app/cham-cong/yeu-cau'), { timeout: 20000 });
        assert.equal(
            await empPage.locator('.o_tp_att_primary_tabs button:has-text("Cần tôi duyệt")').count(),
            0,
            'Regular employee must NOT see "Cần tôi duyệt" tab',
        );
        checks.push('Single sidebar entry "Yêu cầu" opens /app/cham-cong/yeu-cau and hides "Cần tôi duyệt" for regular employee');

        // Open 2-step "+ Tạo yêu cầu" modal -> verify 3 groups + 8 types + zero technical jargon
        await empPage.locator('.o_tp_att_req_actions button:has-text("Tạo yêu cầu")').click();
        const modal = empPage.locator('.modal:has(.o_tp_att_modal)').last();
        await modal.waitFor({ timeout: 15000 });
        await modal.locator('.o_tp_att_type_card').first().waitFor({ timeout: 15000 });
        const groupCount = await modal.locator('.o_tp_att_type_group').count();
        const cardCount = await modal.locator('.o_tp_att_type_card').count();
        assert.equal(groupCount, 3, `Expected 3 request type groups, got ${groupCount}`);
        assert.equal(cardCount, 8, `Expected 8 attendance request types, got ${cardCount}`);
        const step1Text = await modal.locator('.o_tp_att_modal').innerText();
        for (const forbidden of ['handler_kind', 'direct_manager_and_system_admins', 'tp.request', 'any_one']) {
            assert.ok(!step1Text.includes(forbidden), `Technical jargon leaked in Step 1 UI: ${forbidden}`);
        }
        await empPage.screenshot({ path: path.join(f.output, '01-desktop-create-modal-types.png') });
        checks.push('2-step Create modal displays 3 human-friendly groups and all 8 attendance request types with zero technical jargon');

        // Choose "Xin về sớm" (early_leave)
        await modal.locator('.o_tp_att_type_card[data-handler="early_leave"]').click();
        await modal.locator('#req_early_date').waitFor({ timeout: 15000 });
        const step2Identity = await modal.locator('.o_tp_att_id_strip').innerText();
        assert.ok(step2Identity.includes(f.empName), `Missing employee name in identity strip: ${step2Identity}`);
        assert.ok(step2Identity.includes(f.thuanName), `Missing direct manager name in identity strip: ${step2Identity}`);

        const routeBoxText = await modal.locator('.o_tp_att_route_box').innerText();
        assert.ok(routeBoxText.includes(f.thuanName), `Direct manager missing from "Đơn sẽ được gửi đến": ${routeBoxText}`);
        assert.ok(routeBoxText.includes('Chỉ cần 1 người'), `Single-level ANY/OR note missing: ${routeBoxText}`);

        // Fill date & time (16:00 on 08:30-17:30 schedule -> 90 phút)
        await modal.locator('#req_early_date').fill(f.earlyDate);
        await modal.locator('#req_early_date').dispatchEvent('change');
        await modal.locator('#req_early_expected').selectOption('16');
        await modal.locator('.tp-time24-minute').first().selectOption('00');
        await modal.locator('.o_tp_att_calc_box:has-text("phút")').waitFor({ timeout: 15000 });

        // Empty reason triggers InlineErrors
        await modal.locator('.modal-footer button:has-text("Gửi yêu cầu")').click();
        await modal.locator('.tp_validation_summary').waitFor({ timeout: 8000 });

        // Fill reason & upload synthetic attachment inside collapsible optional section
        await modal.locator('#req_description').fill(f.earlyReason);
        await modal.locator('details.o_tp_att_optional > summary').click();
        await modal.locator('#req_attachments').setInputFiles(f.attachmentPath);
        await modal.locator('.o_tp_att_file_list li:has-text("minh-chung-hub.txt")').waitFor({ timeout: 15000 });
        await empPage.screenshot({ path: path.join(f.output, '02-desktop-early-leave-form.png') });

        // Submit!
        await modal.locator('.modal-footer button:has-text("Gửi yêu cầu")').click();
        await modal.waitFor({ state: 'hidden', timeout: 20000 });

        // Row appears in list -> verify DEC-044 filter -> clear filter
        const earlyRow = empPage.locator('.o_tp_att_row:has-text("Xin về sớm")').first();
        await earlyRow.waitFor({ timeout: 20000 });
        earlyCode = (await earlyRow.locator('.o_tp_att_code').innerText()).trim();
        assert.ok(earlyCode.length > 0, 'Missing generated request code');

        // DEC-044 filter by early_leave
        await empPage.locator('.o_tp_att_filter_bar select[aria-label="Loại đơn"]').selectOption('early_leave');
        await empPage.locator('.o_tp_att_filter_bar button:has-text("Áp dụng")').click();
        await empPage.locator('.filter_chip:has-text("Xin về sớm")').waitFor({ timeout: 10000 });
        await empPage.locator('.o_tp_att_filter_bar button:has-text("Xóa lọc")').click();
        await empPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().waitFor({ timeout: 10000 });

        // Click row -> opens IN-CONTEXT DETAIL (keeps Chấm công sidebar visible + URL ?don=<id>)
        await empPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().click();
        await empPage.locator('.o_tp_att_detail_wrap').waitFor({ timeout: 20000 });
        await empPage.waitForURL((url) => url.pathname.includes('/app/cham-cong/yeu-cau') && url.searchParams.has('don'), { timeout: 15000 });
        earlyReqId = Number(new URL(empPage.url()).searchParams.get('don'));
        assert.ok(earlyReqId > 0, `Invalid ?don param in URL: ${empPage.url()}`);
        assert.ok(await empPage.locator('.o_tp_hr_sidebar').first().isVisible(), 'Chấm công sidebar disappeared on in-context detail view');
        const detailText = await empPage.locator('.o_tp_att_detail_wrap').innerText();
        assert.ok(detailText.includes(earlyCode), `Detail missing code ${earlyCode}`);
        assert.ok(detailText.includes('minh-chung-hub.txt'), 'Detail missing uploaded attachment');
        const attHref = await empPage.locator('.o_tp_att_detail_wrap a[href*="/tp_request/attachment/"]').first().getAttribute('href');
        assert.ok(attHref, 'Attachment download link not found in detail view');
        uploadedAttachmentUrl = new URL(attHref, f.base).toString();
        const ownerDlResp = await empPage.request.get(uploadedAttachmentUrl);
        assert.equal(ownerDlResp.status(), 200, `Owner attachment download expected 200, got ${ownerDlResp.status()}`);
        await empPage.screenshot({ path: path.join(f.output, '03-desktop-in-context-detail.png') });

        // F5 Reload preserves in-context detail
        await empPage.reload({ waitUntil: 'domcontentloaded' });
        await empPage.locator(`.o_tp_att_detail_wrap:has-text("${earlyCode}")`).waitFor({ timeout: 25000 });
        assert.ok(empPage.url().includes(`don=${earlyReqId}`), `URL lost ?don after F5: ${empPage.url()}`);

        // Browser Back returns to list; Browser Forward returns to detail
        await empPage.goBack({ waitUntil: 'domcontentloaded' });
        await empPage.locator('.o_tp_att_table_wrap').waitFor({ timeout: 20000 });
        await empPage.goForward({ waitUntil: 'domcontentloaded' });
        await empPage.locator(`.o_tp_att_detail_wrap:has-text("${earlyCode}")`).waitFor({ timeout: 20000 });

        // Legacy URL /app/cham-cong/don-cua-toi compatibility
        await empPage.goto(`${f.base}/app/cham-cong/don-cua-toi`, { waitUntil: 'domcontentloaded' });
        await empPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().waitFor({ timeout: 20000 });
        checks.push(`Employee submitted Early Leave (${earlyCode}) with attachment, verified DEC-044 filter, in-context detail, F5, Back/Forward & legacy URL`);
        await empCtx.close();

        // =========================================================================
        // 2. Desktop 1440x900 — Orphan Employee (missing Direct Manager):
        //    HARD BLOCK on submit button, Draft save works, Attachment 403 isolation
        // =========================================================================
        const { ctx: orphanCtx, page: orphanPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.orphanLogin, f.orphanPassword, { width: 1440, height: 900 },
        );
        attachErrorListeners(orphanPage, 'orphan-desktop', errors);

        // Unauthorized attachment download MUST return 403
        const unauthResp = await orphanPage.request.get(uploadedAttachmentUrl);
        assert.equal(unauthResp.status(), 403, `Unrelated user attachment download expected 403, got ${unauthResp.status()}`);

        await orphanPage.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await orphanPage.locator('.o_tp_att_req_page').waitFor({ timeout: 30000 });
        await orphanPage.locator('.o_tp_att_req_actions button:has-text("Tạo yêu cầu")').click();
        const orphanModal = orphanPage.locator('.modal:has(.o_tp_att_modal)').last();
        await orphanModal.waitFor({ timeout: 15000 });
        await orphanModal.locator('.o_tp_att_type_card[data-handler="leave_request"]').click();
        await orphanModal.locator('#req_leave_from').waitFor({ timeout: 15000 });

        // Warning box MUST be visible & "Gửi yêu cầu" MUST be disabled, while "Lưu nháp" is enabled!
        await orphanModal.locator('.route_block_box').waitFor({ timeout: 10000 });
        const submitBtn = orphanModal.locator('.modal-footer button:has-text("Gửi yêu cầu")');
        const draftBtn = orphanModal.locator('.modal-footer button:has-text("Lưu nháp")');
        assert.equal(await submitBtn.isDisabled(), true, 'Missing-manager user MUST have "Gửi yêu cầu" disabled');
        assert.equal(await draftBtn.isDisabled(), false, 'Missing-manager user MUST be allowed to "Lưu nháp"');

        await orphanModal.locator('#req_leave_from').fill(f.earlyDate);
        await orphanModal.locator('#req_leave_from').dispatchEvent('change');
        await orphanModal.locator('#req_leave_to').fill(f.earlyDate);
        await orphanModal.locator('#req_leave_to').dispatchEvent('change');
        await orphanModal.locator('#req_description').fill('Lưu nháp khi chưa cấu hình quản lý trực tiếp');
        await orphanPage.screenshot({ path: path.join(f.output, '04-desktop-missing-manager-draft-only.png') });

        await draftBtn.click();
        await orphanModal.waitFor({ state: 'hidden', timeout: 20000 });
        await orphanPage.locator('.o_tp_att_row:has-text("Nháp")').first().waitFor({ timeout: 15000 });
        checks.push('Missing-manager user blocked from submitting (button disabled + warning), allowed to save Draft, and got HTTP 403 on unrelated attachment');
        await orphanCtx.close();

        // =========================================================================
        // 3. Desktop 1440x900 — Direct Manager (Thuận, regular user):
        //    Sees live sidebar badge, receives BOTH Employee & System Admin (Nam) requests,
        //    approves Nam's request in-context, downloads employee attachment (200)
        // =========================================================================
        const { ctx: mgrCtx, page: mgrPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.thuanLogin, f.thuanPassword, { width: 1440, height: 900 },
        );
        attachErrorListeners(mgrPage, 'mgr-desktop', errors);

        const mgrDlResp = await mgrPage.request.get(uploadedAttachmentUrl);
        assert.equal(mgrDlResp.status(), 200, `Direct Manager attachment download expected 200, got ${mgrDlResp.status()}`);

        await mgrPage.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await mgrPage.locator('.o_tp_att_req_page').waitFor({ timeout: 30000 });
        await mgrPage.locator('.o_tp_hr_sb_badge').first().waitFor({ timeout: 15000 });

        // Switch to "Cần tôi duyệt" tab
        await mgrPage.locator('.o_tp_att_primary_tabs button:has-text("Cần tôi duyệt")').click();
        await mgrPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().waitFor({ timeout: 15000 });
        await mgrPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).first().waitFor({ timeout: 15000 });
        const deskTableOverflow = await mgrPage.evaluate(() => {
            const w = document.querySelector('.o_tp_att_table_wrap');
            return w ? w.scrollWidth - w.clientWidth : 0;
        });
        assert.ok(deskTableOverflow <= 2, `Desktop manager queue table overflowed horizontally: ${deskTableOverflow}px`);
        await mgrPage.screenshot({ path: path.join(f.output, '05-desktop-manager-queue.png') });

        // Open Nam's request (System Admin requester!) in-context detail and approve it
        await mgrPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).first().click();
        await mgrPage.locator(`.o_tp_att_detail_wrap:has-text("${f.namCode}")`).waitFor({ timeout: 15000 });
        await mgrPage.locator('.o_tp_att_detail_hero button:has-text("Phê duyệt")').click();
        const decModal = mgrPage.locator('.modal:has(.o_tp_att_modal)').last();
        await decModal.waitFor({ timeout: 15000 });
        await decModal.locator('#att_dec_note').fill('Quản lý trực tiếp Thuận duyệt đơn cho Admin hệ thống Nam');
        await decModal.locator('.modal-footer button.btn-success').click();
        await decModal.waitFor({ state: 'hidden', timeout: 20000 });
        await mgrPage.locator('.o_tp_att_detail_hero .o_tp_att_status:has-text("Đã duyệt")').waitFor({ timeout: 15000 });

        // Return to list -> Nam's request gone from "Cần tôi duyệt" and visible in "Đã xử lý"
        await mgrPage.locator('.o_tp_att_detail_nav button:has-text("Quay lại")').click();
        await mgrPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).waitFor({ state: 'detached', timeout: 15000 });
        await mgrPage.locator('.o_tp_att_primary_tabs button:has-text("Đã xử lý")').click();
        await mgrPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).first().waitFor({ timeout: 15000 });
        checks.push(`Direct Manager (regular user) saw live badge, approved System Admin (${f.namCode}) in-context, and downloaded employee attachment (200)`);
        await mgrCtx.close();

        // =========================================================================
        // 4. Desktop 1440x900 — System Admin:
        //    Verifies single-level ANY/OR (Nam's request GONE from queue), approves Early Leave,
        //    checks Company-wide Monitor
        // =========================================================================
        const { ctx: sysCtx, page: sysPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.sysLogin, f.sysPassword, { width: 1440, height: 900 },
        );
        attachErrorListeners(sysPage, 'sys-desktop', errors);

        // Legacy URL /app/cham-cong/can-duyet opens Cần tôi duyệt tab cleanly
        await sysPage.goto(`${f.base}/app/cham-cong/can-duyet`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_tp_att_req_page').waitFor({ timeout: 30000 });
        await sysPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().waitFor({ timeout: 15000 });
        assert.equal(
            await sysPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).count(),
            0,
            `Single-level ANY/OR violated: ${f.namCode} approved by Thuận still appears in System Admin queue!`,
        );

        // Check 8-column "Cần tôi duyệt" (with 4 action buttons) at compact laptop widths before approving
        for (const vp of [
            { width: 1200, height: 720, tag: 'to_approve-1200x720' },
            { width: 1280, height: 720, tag: 'to_approve-1280x720' },
        ]) {
            await sysPage.setViewportSize({ width: vp.width, height: vp.height });
            await sysPage.waitForTimeout(150);
            const m = await inspectResponsiveLayout(sysPage, false, vp.tag);
            assertResponsiveMetrics(m, { expectCardMode: false });
        }
        await sysPage.setViewportSize({ width: 1440, height: 900 });
        await sysPage.waitForTimeout(150);

        // Approve Early Leave directly from table row
        const sysEarlyRow = sysPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first();
        await sysEarlyRow.locator('button:has-text("Duyệt")').click();
        const sysDec = sysPage.locator('.modal:has(.o_tp_att_modal)').last();
        await sysDec.waitFor({ timeout: 15000 });
        await sysDec.locator('#att_dec_note').fill('Admin hệ thống duyệt đơn xin về sớm');
        await sysDec.locator('.modal-footer button.btn-success').click();
        await sysDec.waitFor({ state: 'hidden', timeout: 20000 });
        await sysPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).waitFor({ state: 'detached', timeout: 15000 });

        // Switch to Đã xử lý -> toggle Giám sát toàn công ty
        await sysPage.locator('.o_tp_att_primary_tabs button:has-text("Đã xử lý")').click();
        await sysPage.locator('.o_tp_att_company_toggle button:has-text("Giám sát toàn công ty")').click();
        await sysPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).first().waitFor({ timeout: 15000 });
        await sysPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().waitFor({ timeout: 15000 });
        await sysPage.screenshot({ path: path.join(f.output, '06-desktop-sysadmin-monitor.png') });

        // Multi-viewport & multi-aspect-ratio responsive verification on "Đã xử lý" (8 cols + Vô hiệu lực + Chi tiết)
        const processedViewports = [
            { width: 2560, height: 1440, card: false, minPageWidth: 2200, tag: 'processed-2560x1440' },
            { width: 1920, height: 1080, card: false, minPageWidth: 1550, shot: 'resp-1920x1080-processed.png', tag: 'processed-1920x1080' },
            { width: 1440, height: 900, card: false, tag: 'processed-1440x900' },
            { width: 1366, height: 768, card: false, shot: 'resp-1366x768-processed.png', tag: 'processed-1366x768' },
            { width: 1280, height: 720, card: false, shot: 'resp-1280x720-processed.png', tag: 'processed-1280x720' },
            { width: 1200, height: 720, card: false, shot: 'resp-1200x720-processed.png', tag: 'processed-1200x720' },
            { width: 1024, height: 768, card: false, shot: 'resp-1024x768-processed.png', tag: 'processed-1024x768' },
            { width: 768, height: 1024, card: true, rowDisplay: 'grid', shot: 'resp-768x1024-tablet.png', tag: 'processed-768x1024' },
            { width: 360, height: 800, card: true, rowDisplay: 'block', shot: 'resp-360x800-mobile.png', tag: 'processed-360x800' },
        ];
        for (const vp of processedViewports) {
            await sysPage.setViewportSize({ width: vp.width, height: vp.height });
            await sysPage.waitForTimeout(180);
            const m = await inspectResponsiveLayout(sysPage, vp.card, vp.tag);
            assertResponsiveMetrics(m, {
                expectCardMode: vp.card,
                expectRowDisplay: vp.rowDisplay,
                minPageWidth: vp.minPageWidth || 0,
            });
            if (vp.shot) {
                await sysPage.screenshot({ path: path.join(f.output, vp.shot) });
            }
        }

        // Verify sidebar collapsed rail mode at 1280x720 + 7-col "Đơn của tôi" mode
        await sysPage.setViewportSize({ width: 1280, height: 720 });
        await sysPage.waitForTimeout(150);
        const collapseBtn = sysPage.locator('.o_tp_hr_sb_collapse').first();
        if (await collapseBtn.count()) {
            await collapseBtn.click();
            await sysPage.waitForTimeout(250);
            const mRail = await inspectResponsiveLayout(sysPage, false, 'processed-1280x720-rail');
            assertResponsiveMetrics(mRail, { expectCardMode: false, minPageWidth: 1180 });
            await sysPage.locator('.o_tp_hr_sb_collapse').first().click();
            await sysPage.waitForTimeout(250);
        }
        await sysPage.locator('.o_tp_att_primary_tabs button:has-text("Đơn của tôi")').click();
        await sysPage.locator(`.o_tp_att_row:has-text("${f.namCode}")`).first().waitFor({ timeout: 15000 });
        const mMine = await inspectResponsiveLayout(sysPage, false, 'mine-1280x720');
        assertResponsiveMetrics(mMine, { expectCardMode: false });

        // Regression check: tp_hr_attendance screens must stay intact after scoping attendance_requests.scss
        await sysPage.goto(`${f.base}/app/cham-cong/tong-quan`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_tp_att_ov').waitFor({ timeout: 25000 });
        const ovOverflow = await sysPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(ovOverflow <= 2, `tp_hr_attendance Overview overflowed horizontally: ${ovOverflow}px`);

        await sysPage.goto(`${f.base}/app/cham-cong/cua-toi`, { waitUntil: 'domcontentloaded' });
        await sysPage.locator('.o_tp_att_mine').waitFor({ timeout: 25000 });
        const mineDeskOverflow = await sysPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(mineDeskOverflow <= 2, `tp_hr_attendance Mine desktop overflowed horizontally: ${mineDeskOverflow}px`);
        await sysPage.setViewportSize({ width: 390, height: 844 });
        await sysPage.waitForTimeout(180);
        const mineMobOverflow = await sysPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(mineMobOverflow <= 2, `tp_hr_attendance Mine mobile overflowed horizontally: ${mineMobOverflow}px`);

        checks.push('System Admin verified single-level ANY/OR, approved Early Leave, Company Monitor, full-frame responsive layout across 360px-2560px (0 clipping/nested scroll), and tp_hr_attendance regression');
        await sysCtx.close();

        // =========================================================================
        // 5. Mobile 390x844 — Employee: Zero Horizontal Overflow on List, Detail & Modal
        // =========================================================================
        const { ctx: mobCtx, page: mobPage } = await loginAs(
            browser, f.base, f.testRequestKey, f.empLogin, f.empPassword, { width: 390, height: 844 },
        );
        attachErrorListeners(mobPage, 'emp-mobile', errors);

        await mobPage.goto(`${f.base}/app/cham-cong/yeu-cau`, { waitUntil: 'domcontentloaded' });
        await mobPage.locator('.o_tp_att_req_page').waitFor({ timeout: 30000 });
        await mobPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().waitFor({ timeout: 15000 });
        const listOverflow = await mobPage.evaluate(() => Math.max(
            document.documentElement.scrollWidth - window.innerWidth,
            (document.querySelector('.o_tp_att_req_page')?.scrollWidth || 0) - window.innerWidth,
        ));
        assert.ok(listOverflow <= 2, `Mobile hub list horizontal overflow: ${listOverflow}px`);
        await mobPage.screenshot({ path: path.join(f.output, '07-mobile-hub-list.png') });

        // Mobile in-context detail
        await mobPage.locator(`.o_tp_att_row:has-text("${earlyCode}")`).first().click();
        await mobPage.locator(`.o_tp_att_detail_wrap:has-text("${earlyCode}")`).waitFor({ timeout: 15000 });
        const detailOverflow = await mobPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert.ok(detailOverflow <= 2, `Mobile in-context detail horizontal overflow: ${detailOverflow}px`);

        // Back to list -> open 2-step Create modal on mobile
        await mobPage.locator('.o_tp_att_detail_nav button:has-text("Quay lại")').click();
        await mobPage.locator('.o_tp_att_req_actions button:has-text("Tạo yêu cầu")').click();
        const mobModal = mobPage.locator('.modal:has(.o_tp_att_modal)').last();
        await mobModal.waitFor({ timeout: 15000 });
        await mobModal.locator('.o_tp_att_type_card').first().waitFor({ timeout: 15000 });
        const modalOverflow = await mobModal.evaluate((el) => {
            const c = el.querySelector('.modal-content') || el;
            return c.scrollWidth - c.clientWidth;
        });
        assert.ok(modalOverflow <= 2, `Mobile create modal horizontal overflow: ${modalOverflow}px`);
        await mobPage.screenshot({ path: path.join(f.output, '08-mobile-create-modal.png') });
        await mobModal.locator('.modal-footer button:has-text("Hủy")').click();
        checks.push('Mobile 390x844 Hub list, in-context detail, and 2-step Create modal fit cleanly with 0 horizontal overflow');
        await mobCtx.close();

        assert.deepEqual(errors, [], `Browser errors encountered: ${errors.join(' | ')}`);
        console.log('PLAYWRIGHT_HUB_PASS:', JSON.stringify(checks, null, 2));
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
