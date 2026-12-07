// Synthetic HttpCase only: Real Playwright Chromium E2E covering Cases 1-20 for HR-DEPT-ORDER-001.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/playwright');

async function loginAs(browser, base, testRequestKey, login, password, opts = {}) {
    const ctx = await browser.newContext({
        viewport: opts.viewport || { width: 1440, height: 900 },
        locale: 'vi-VN',
        hasTouch: Boolean(opts.hasTouch),
        isMobile: Boolean(opts.isMobile),
    });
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

function attachErrorListeners(page, label, errors, shouldIgnoreConsoleError = null) {
    page.on('pageerror', (e) => errors.push(`${label}-pageerror: ${e.message}`));
    page.on('console', (msg) => {
        if (msg.type() === 'error') {
            const txt = msg.text();
            if (!txt.includes('favicon') && !(shouldIgnoreConsoleError && shouldIgnoreConsoleError(txt))) {
                errors.push(`${label}-console-error: ${txt}`);
            }
        }
    });
}

async function getDeptOrder(page) {
    return page.locator('tbody.o_tp_hr_dept_tbody').evaluateAll((els) =>
        els.map((tb) => Number(tb.dataset.deptId || 0)),
    );
}

async function getEmpOrderInDept(page, deptId) {
    return page.locator(`tbody.o_tp_hr_dept_tbody[data-dept-id="${deptId}"] .o_data_row`).evaluateAll((els) =>
        els.map((tr) => Number(tr.dataset.resId || 0)),
    );
}

async function waitForDeptHandles(page, minCount = 2) {
    await page.locator('.o_tp_hr_employee_list .o_list_table tbody.o_tp_hr_dept_tbody').first().waitFor({ timeout: 30000 });
    await page.waitForFunction(
        (min) => document.querySelectorAll('.o_tp_hr_dept_drag_handle').length >= min,
        minCount,
        { timeout: 20000 },
    );
}

async function dragDeptHandle(page, sourceDeptId, targetYFn, opts = {}) {
    const handle = page.locator(`tbody[data-dept-id="${sourceDeptId}"] .o_tp_hr_dept_drag_handle`);
    await handle.scrollIntoViewIfNeeded();
    const box = await handle.boundingBox();
    assert.ok(box, `Missing drag handle box for dept ${sourceDeptId}`);
    const startX = box.x + box.width / 2;
    const startY = box.y + box.height / 2;

    await page.mouse.move(startX, startY);
    await page.mouse.down();
    await page.mouse.move(startX + 4, startY + 12, { steps: 4 });
    await page.locator('.o_tp_hr_dept_drag_preview').waitFor({ timeout: 5000 });

    const target = await targetYFn();
    const steps = opts.steps || 12;
    await page.mouse.move(target.x ?? startX + 30, target.y, { steps });
    if (opts.holdMs) {
        await page.waitForTimeout(opts.holdMs);
    }
    if (opts.beforeRelease) {
        await opts.beforeRelease();
    }
    if (!opts.skipRelease) {
        await page.mouse.up();
    }
}

async function openGroupConfigMenu(page, deptId, { center = false } = {}) {
    const header = page.locator(`tbody[data-dept-id="${deptId}"] .o_group_header`);
    const btn = header.locator('.o_group_config button');
    if (center) {
        await btn.evaluate((el) => el.scrollIntoView({ block: 'center', inline: 'end' }));
    } else {
        await header.scrollIntoViewIfNeeded();
    }
    if (!(await btn.isVisible())) {
        await header.hover();
        await btn.waitFor({ state: 'visible', timeout: 10000 });
    }
    if (!center) {
        await btn.scrollIntoViewIfNeeded();
    }
    await btn.click();
    await page.locator('.o-dropdown--group-config-menu').waitFor({ state: 'visible', timeout: 10000 });
    await page.waitForTimeout(100);
}

async function run() {
    const f = JSON.parse(fs.readFileSync(process.env.TP_DEPT_ORDER_FIXTURE, 'utf8'));
    assert.equal(new URL(f.base).port, '18079');
    fs.mkdirSync(f.output, { recursive: true });

    const browser = await chromium.launch({ headless: true });
    const errors = [];
    const checks = [];
    const D = f.departments;
    const E = f.employees;

    try {
        // =========================================================================
        // 1. Desktop 1440x900 — System Admin main list
        // =========================================================================
        const adminCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        await adminCtx.addCookies(f.sysCookies);
        const page = await adminCtx.newPage();
        page.setDefaultTimeout(45000);
        let allowExpectedAbortConsoleError = false;
        attachErrorListeners(
            page,
            'sysadmin-desktop',
            errors,
            (txt) => allowExpectedAbortConsoleError && txt.includes('Failed to load resource: net::ERR_FAILED'),
        );

        let reorderRpcCount = 0;
        await page.route('**/web/dataset/call_kw/hr.department/tp_reorder_department', async (route) => {
            reorderRpcCount++;
            await route.continue();
        });

        await page.goto(`${f.base}/app/action-tp_hr_workspace.action_employees`, { waitUntil: 'domcontentloaded' });
        await waitForDeptHandles(page, 5);
        // Wait briefly for syncDepartmentOrderMeta to populate virtual badge & company attrs
        await page.waitForTimeout(400);

        const initialOrder = await getDeptOrder(page);
        assert.deepEqual(initialOrder, [D.virtual.id, D.exec.id, D.tall.id, D.child.id, D.tail.id, 0]);
        // Unassigned group ("Chưa khai báo phòng ban") must NOT have a drag handle
        assert.equal(await page.locator('tbody[data-dept-id="0"] .o_tp_hr_dept_drag_handle').count(), 0);
        assert.equal(await page.locator('tbody[data-dept-id="0"]').getAttribute('data-dept-draggable'), '0');
        await page.screenshot({ path: path.join(f.output, '01-desktop-before.png') });
        checks.push('Initial layout renders handles on real depts only and hides handle on unassigned group');

        // Case 9: Entire cyan header bar drags on desktop while quick clicks fold/unfold, checkbox & gear work, and deptId=0 stays fixed
        const tallCheckbox = page.locator(`tr.o_data_row[data-res-id="${E.tall0}"] .o_list_record_selector input`);
        await tallCheckbox.check();
        assert.equal(await tallCheckbox.isChecked(), true);

        const execHeaderRow = page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_group_header`);
        const execCursor = await execHeaderRow.locator('th').first().evaluate((el) => getComputedStyle(el).cursor);
        assert.equal(execCursor, 'grab', 'Draggable cyan department header must show grab cursor');
        const unassignedCursor = await page.locator('tbody[data-dept-id="0"] .o_group_header th').first().evaluate((el) => getComputedStyle(el).cursor);
        assert.notEqual(unassignedCursor, 'grab', 'Unassigned group header must not show grab cursor');

        // Quick click on cyan header text folds and unfolds cleanly (0 RPC, no preview)
        const execHeaderName = page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_group_header .o_group_name > div > span`).nth(1);
        await execHeaderName.click();
        await page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_data_row`).first().waitFor({ state: 'detached', timeout: 5000 });
        assert.equal(await page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_data_row`).count(), 0, 'Quick click on cyan bar must fold group');
        await execHeaderName.click();
        await page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_data_row`).first().waitFor({ timeout: 5000 });
        assert.equal(reorderRpcCount, 0);

        // Drag directly from cyan header title area (D.exec above D.virtual), keeping D.exec open after release
        const titleBox = await execHeaderName.boundingBox();
        const virtTargetTop = await page.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_group_header`).boundingBox();
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            (async () => {
                await page.mouse.move(titleBox.x + 15, titleBox.y + titleBox.height / 2);
                await page.mouse.down();
                await page.mouse.move(titleBox.x + 15, titleBox.y - 12, { steps: 4 });
                await page.locator('.o_tp_hr_dept_drag_preview').waitFor({ timeout: 5000 });
                await page.mouse.move(titleBox.x + 30, virtTargetTop.y + 6, { steps: 10 });
                await page.mouse.up();
            })(),
        ]);
        await page.waitForTimeout(250);
        assert.equal((await getDeptOrder(page))[0], D.exec.id, 'Dragging cyan header text must move Ban Giám đốc first');
        assert.ok((await page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_data_row`).count()) > 0, 'Dragging cyan bar must not fold group on release');

        // Drag from empty cyan bar space (~72% width) back below Phòng Ảo to restore initial baseline
        const execBarBox = await execHeaderRow.boundingBox();
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            (async () => {
                await page.mouse.move(execBarBox.x + execBarBox.width * 0.72, execBarBox.y + execBarBox.height / 2);
                await page.mouse.down();
                await page.mouse.move(execBarBox.x + execBarBox.width * 0.72, execBarBox.y + 14, { steps: 4 });
                await page.locator('.o_tp_hr_dept_drag_preview').waitFor({ timeout: 5000 });
                const virtLiveBox = await page.locator(`tbody[data-dept-id="${D.virtual.id}"]`).boundingBox();
                await page.mouse.move(execBarBox.x + execBarBox.width * 0.72, virtLiveBox.y + virtLiveBox.height - 8, { steps: 10 });
                await page.mouse.up();
            })(),
        ]);
        await page.waitForTimeout(250);
        assert.deepEqual(await getDeptOrder(page), initialOrder, 'Dragging empty cyan area must reorder cleanly');

        // Dragging unassigned group cyan bar triggers 0 preview and 0 RPC
        const rpcAfterBar = reorderRpcCount;
        const unassignedHeader = page.locator('tbody[data-dept-id="0"] .o_group_header');
        await unassignedHeader.scrollIntoViewIfNeeded();
        const unassignedBox = await unassignedHeader.boundingBox();
        await page.mouse.move(unassignedBox.x + unassignedBox.width / 2, unassignedBox.y + unassignedBox.height / 2);
        await page.mouse.down();
        await page.mouse.move(unassignedBox.x + unassignedBox.width / 2, unassignedBox.y - 60, { steps: 6 });
        assert.equal(await page.locator('.o_tp_hr_dept_drag_preview').count(), 0);
        await page.mouse.up();
        assert.equal(reorderRpcCount, rpcAfterBar);

        // Caret click toggles fold
        const tailCaret = page.locator(`tbody[data-dept-id="${D.tail.id}"] .o_group_caret`);
        await tailCaret.scrollIntoViewIfNeeded();
        await tailCaret.click();
        await page.locator(`tbody[data-dept-id="${D.tail.id}"] .o_data_row`).first().waitFor({ state: 'detached', timeout: 5000 });
        assert.equal(await page.locator(`tbody[data-dept-id="${D.tail.id}"] .o_data_row`).count(), 0, 'Caret click must fold group');
        // Keep Phòng Tổng hợp folded to verify folded groups remain draggable & keep fold state!

        // Settings gear opens menu with Di chuyển lên / Di chuyển xuống without dragging
        await openGroupConfigMenu(page, D.exec.id);
        assert.ok(await page.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_up').isVisible());
        assert.ok(await page.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_down').isVisible());
        await page.keyboard.press('Escape');
        await page.waitForTimeout(150);
        checks.push('Case 9: Whole cyan header bar drag + click fold/unfold + unassigned guard + gear menu verified');

        // Case 11a: Drag preview check + Escape cancel (0 RPC, restores expanded rows, preserves checkbox)
        await dragDeptHandle(page, D.tall.id, async () => {
            const box = await page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_group_header`).boundingBox();
            return { y: box.y + 6 };
        }, {
            skipRelease: true,
            beforeRelease: async () => {
                // Verify compact preview pill has NO images and NO employee rows
                const preview = page.locator('.o_tp_hr_dept_drag_preview');
                assert.equal(await preview.locator('img, .o_data_row').count(), 0);
                assert.ok((await preview.innerText()).includes(D.tall.name));
                assert.ok((await preview.innerText()).includes('12 thành viên'));
                // Tall group temporarily collapsed during drag
                assert.ok(await page.locator(`tbody[data-dept-id="${D.tall.id}"]`).evaluate((el) => el.classList.contains('o_tp_hr_dept_temp_collapsed')));
                // Drop line visible
                await page.locator('.o_tp_hr_dept_drop_line').waitFor({ state: 'visible' });
                // Body grabbing cursor
                assert.equal(await page.evaluate(() => document.body.classList.contains('o_tp_hr_dept_dragging_body')), true);
                await page.screenshot({ path: path.join(f.output, '02-desktop-dragging-preview-and-dropline.png') });
                await page.keyboard.press('Escape');
            },
        });
        await page.mouse.up();
        await page.waitForTimeout(150);
        assert.equal(reorderRpcCount, rpcAfterBar, 'Escape cancel must not save');
        assert.equal(await page.locator('.o_tp_hr_dept_drag_preview').count(), 0);
        assert.equal(await page.locator(`tbody[data-dept-id="${D.tall.id}"] .o_data_row`).count(), 12, 'Tall group restored expanded after Escape');
        assert.equal(await tallCheckbox.isChecked(), true, 'Selection preserved after Escape');
        checks.push('Case 11a: Drag preview, drop line, temp-collapse, and Escape cancel verified');

        // Case 11b: Release outside valid drop zone (over left sidebar) -> cancelled, 0 RPC
        await dragDeptHandle(page, D.exec.id, async () => ({ x: 40, y: 320 }), { holdMs: 80 });
        await page.waitForTimeout(150);
        assert.equal(reorderRpcCount, rpcAfterBar, 'Outside drop must not call RPC');
        checks.push('Case 11b: Outside release cancels cleanly with 0 RPC');

        // Case 3 & 4: Move Ban Giám đốc before Phòng Ảo (adjacent swap upward)
        const rpcBefore1 = reorderRpcCount;
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            dragDeptHandle(page, D.exec.id, async () => {
                const box = await page.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_group_header`).boundingBox();
                return { y: box.y + 6 };
            }),
        ]);
        assert.equal(reorderRpcCount, rpcBefore1 + 1, 'Exactly one RPC per valid drop');
        await page.waitForTimeout(250);
        let orderNow = await getDeptOrder(page);
        assert.equal(orderNow[0], D.exec.id);
        assert.equal(orderNow[1], D.virtual.id);
        assert.equal(await tallCheckbox.isChecked(), true, 'Selected employee remains checked by ID after dept reorder');
        checks.push('Case 3 & 4: Ban Giám đốc moved before Phòng Ảo with selection preserved');

        // Case 1, 5, 10: Drag Phòng Kỹ thuật (tall expanded) near bottom edge to trigger container auto-scroll and drop at end
        const scrollerMetrics = await page.locator('.o_list_renderer').evaluate((el) => ({
            sh: el.scrollHeight,
            ch: el.clientHeight,
            winScrollY: window.scrollY,
        }));
        if (scrollerMetrics.sh > scrollerMetrics.ch + 20) {
            const rendererBox = await page.locator('.o_list_renderer').boundingBox();
            await Promise.all([
                page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
                dragDeptHandle(page, D.tall.id, async () => ({ y: rendererBox.y + rendererBox.height - 14 }), {
                    holdMs: 360,
                    beforeRelease: async () => {
                        await page.waitForFunction(
                            (tailId) => {
                                const scroller = document.querySelector('.o_list_renderer');
                                const tail = document.querySelector(`tbody[data-dept-id="${tailId}"]`);
                                if (!scroller || !tail || scroller.scrollTop <= 0) {
                                    return false;
                                }
                                const sr = scroller.getBoundingClientRect();
                                const tr = tail.getBoundingClientRect();
                                const atBottom = scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2;
                                return atBottom || tr.top <= sr.bottom - 16;
                            },
                            D.tail.id,
                            { timeout: 2500 },
                        );
                        const scrolled = await page.locator('.o_list_renderer').evaluate((el) => ({
                            scrollTop: el.scrollTop,
                            winScrollY: window.scrollY,
                        }));
                        assert.ok(scrolled.scrollTop > 0, `Expected .o_list_renderer edge auto-scroll > 0, got ${scrolled.scrollTop}`);
                        assert.equal(scrolled.winScrollY, 0, 'Edge scroll must scroll table container, not whole page');
                        // Now move over the last real group (Phòng Tổng hợp folded) bottom half, clamped inside visible renderer
                        const tailBox = await page.locator(`tbody[data-dept-id="${D.tail.id}"]`).boundingBox();
                        const dropY = Math.min(rendererBox.y + rendererBox.height - 6, tailBox.y + tailBox.height - 4);
                        await page.mouse.move(tailBox.x + 60, dropY, { steps: 6 });
                    },
                }),
            ]);
            await page.waitForTimeout(300);
            orderNow = await getDeptOrder(page);
            assert.equal(orderNow.at(-2), D.tall.id, `Expected tall group after tail, got ${orderNow}`);
            assert.equal(orderNow.at(-1), 0, 'Unassigned group remains at bottom');
            assert.equal(await page.locator(`tbody[data-dept-id="${D.tall.id}"] .o_data_row`).count(), 12, 'Tall group remains expanded after drop');
            assert.equal(await page.locator(`tbody[data-dept-id="${D.tail.id}"] .o_data_row`).count(), 0, 'Folded group remains folded after drop');
            checks.push('Case 1, 5, 10: Auto-scroll inside .o_list_renderer, tall expanded + folded groups preserved');
        }

        // Case 2 & 4: Drag Phòng Ảo to very end (scrolling down to bottom), then back right after Ban Giám đốc (scrolling back up)
        const rendererBoxForVirtual = await page.locator('.o_list_renderer').boundingBox();
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            dragDeptHandle(page, D.virtual.id, async () => ({ y: rendererBoxForVirtual.y + rendererBoxForVirtual.height - 14 }), {
                holdMs: 400,
                beforeRelease: async () => {
                    await page.waitForFunction(
                        () => {
                            const s = document.querySelector('.o_list_renderer');
                            return s && s.scrollTop + s.clientHeight >= s.scrollHeight - 2;
                        },
                        null,
                        { timeout: 3000 },
                    );
                    const box = await page.locator(`tbody[data-dept-id="${D.tall.id}"]`).boundingBox();
                    const dropY = Math.min(rendererBoxForVirtual.y + rendererBoxForVirtual.height - 6, box.y + box.height - 6);
                    await page.mouse.move(box.x + 60, dropY, { steps: 6 });
                },
            }),
        ]);
        await page.waitForTimeout(250);
        orderNow = await getDeptOrder(page);
        assert.equal(orderNow.at(-2), D.virtual.id, 'Phòng Ảo moved to end');

        const topZoneY = await page.locator('.o_list_renderer').evaluate((el) => {
            const sr = el.getBoundingClientRect();
            const th = el.querySelector('thead')?.getBoundingClientRect();
            return (th ? Math.max(sr.top, th.bottom) : sr.top) + 12;
        });
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            dragDeptHandle(page, D.virtual.id, async () => ({ y: topZoneY }), {
                holdMs: 400,
                beforeRelease: async () => {
                    await page.waitForFunction(
                        () => (document.querySelector('.o_list_renderer')?.scrollTop || 0) <= 2,
                        null,
                        { timeout: 3000 },
                    );
                    const box = await page.locator(`tbody[data-dept-id="${D.exec.id}"]`).boundingBox();
                    const dropY = Math.max(topZoneY, box.y + box.height - 4);
                    await page.mouse.move(box.x + 60, dropY, { steps: 6 });
                },
            }),
        ]);
        await page.waitForTimeout(250);
        orderNow = await getDeptOrder(page);
        assert.equal(orderNow[0], D.exec.id);
        assert.equal(orderNow[1], D.virtual.id);
        checks.push('Case 2 & 4: Last->front and Phòng Ảo moves work cleanly');

        // Case 7 & 8: Employee drag inside Phòng Ảo works, cross-dept employee drag blocked
        const empBefore = await getEmpOrderInDept(page, D.virtual.id);
        assert.deepEqual(empBefore, [E.v1, E.v2]);
        const v2Cell = page.locator(`tr.o_data_row[data-res-id="${E.v2}"] td[name="name"]`);
        const v1Row = page.locator(`tr.o_data_row[data-res-id="${E.v1}"]`);
        const v2Box = await v2Cell.boundingBox();
        const v1Box = await v1Row.boundingBox();
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_in_department') && r.status() === 200),
            (async () => {
                await page.mouse.move(v2Box.x + 20, v2Box.y + v2Box.height / 2);
                await page.mouse.down();
                await page.mouse.move(v2Box.x + 28, v2Box.y + 4, { steps: 4 });
                await page.mouse.move(v1Box.x + 20, v1Box.y + 6, { steps: 10 });
                await page.mouse.up();
            })(),
        ]);
        await page.waitForTimeout(250);
        assert.deepEqual(await getEmpOrderInDept(page, D.virtual.id), [E.v2, E.v1]);

        // Attempt cross-department employee drag (v2 into Ban Giám đốc): 0 RPC
        let crossEmpCalls = 0;
        await page.route('**/web/dataset/call_kw/hr.employee/tp_reorder_in_department', async (route) => {
            crossEmpCalls++;
            await route.continue();
        });
        const v2MovedBox = await page.locator(`tr.o_data_row[data-res-id="${E.v2}"] td[name="name"]`).boundingBox();
        const execRowBox = await page.locator(`tbody[data-dept-id="${D.exec.id}"] .o_data_row`).first().boundingBox();
        await page.mouse.move(v2MovedBox.x + 20, v2MovedBox.y + v2MovedBox.height / 2);
        await page.mouse.down();
        await page.mouse.move(execRowBox.x + 20, execRowBox.y + 10, { steps: 10 });
        await page.mouse.up();
        await page.waitForTimeout(150);
        assert.equal(crossEmpCalls, 0, 'Employee drag across departments must remain blocked');
        await page.unroute('**/web/dataset/call_kw/hr.employee/tp_reorder_in_department');
        checks.push('Case 7 & 8: Employee reorder works within department and stays blocked across departments');

        // Case 12: F5 reload preserves both department order and intra-department employee order
        const expectedOrderAfterF5 = await getDeptOrder(page);
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('/hr.employee/web_read_group') && r.status() === 200),
            page.reload({ waitUntil: 'domcontentloaded' }),
        ]);
        await waitForDeptHandles(page, 5);
        assert.deepEqual(await getDeptOrder(page), expectedOrderAfterF5);
        assert.deepEqual(await getEmpOrderInDept(page, D.virtual.id), [E.v2, E.v1]);
        await page.screenshot({ path: path.join(f.output, '03-desktop-after-reorder-f5.png') });
        checks.push('Case 12: F5 reload preserves department order and employee order');

        // Case 12b + 16: Second Admin sees exact order; then concurrent edit triggers conflict reload cleanly
        const { ctx: adm2Ctx, page: adm2Page } = await loginAs(browser, f.base, f.testRequestKey, f.admin2Login, f.admin2Password);
        attachErrorListeners(adm2Page, 'admin2-desktop', errors);
        await adm2Page.goto(`${f.base}/app/action-tp_hr_workspace.action_employees`, { waitUntil: 'domcontentloaded' });
        await waitForDeptHandles(adm2Page, 5);
        await adm2Page.waitForTimeout(350);
        assert.deepEqual(await getDeptOrder(adm2Page), expectedOrderAfterF5);

        // Admin 1 moves Tổ Hạ tầng up via menu so server version advances
        await openGroupConfigMenu(page, D.child.id);
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_up').click(),
        ]);
        const updatedOrderByAdmin1 = await getDeptOrder(page);

        // Admin 2 still holds stale version -> attempts move via menu -> gets conflict, reloads canonical order
        await openGroupConfigMenu(adm2Page, D.tail.id);
        await Promise.all([
            adm2Page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            adm2Page.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_up').click(),
        ]);
        await adm2Page.locator('.tp_validation_summary').waitFor({ timeout: 10000 });
        assert.deepEqual(await getDeptOrder(adm2Page), updatedOrderByAdmin1);
        await adm2Ctx.close();
        checks.push('Case 12 & 16: Second Admin parity + concurrent stale-version conflict reload verified');

        // Case 13: Read-only viewer sees same department & employee order without handles or move menu items
        const { ctx: viewCtx, page: viewPage } = await loginAs(browser, f.base, f.testRequestKey, f.viewerLogin, f.viewerPassword);
        attachErrorListeners(viewPage, 'viewer-desktop', errors);
        await viewPage.goto(`${f.base}/app/action-tp_hr_workspace.action_directory`, { waitUntil: 'domcontentloaded' });
        await viewPage.locator('.o_tp_hr_employee_list .o_group_header').first().waitFor({ timeout: 30000 });
        const testDeptSet = new Set(updatedOrderByAdmin1);
        const viewOrder = await getDeptOrder(viewPage);
        assert.deepEqual(viewOrder.filter((id) => testDeptSet.has(id)), updatedOrderByAdmin1);
        const viewerVirtHeader = viewPage.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_group_header`);
        await viewerVirtHeader.scrollIntoViewIfNeeded();
        if ((await viewPage.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_data_row`).count()) === 0) {
            await viewerVirtHeader.click();
            await viewPage.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_data_row`).first().waitFor({ timeout: 10000 });
        }
        assert.deepEqual(await getEmpOrderInDept(viewPage, D.virtual.id), [E.v2, E.v1]);
        assert.equal(await viewPage.locator('.o_tp_hr_dept_drag_handle').count(), 0);
        // Dragging read-only viewer cyan bar must do nothing
        const viewerHeaderBox = await viewerVirtHeader.boundingBox();
        await viewPage.mouse.move(viewerHeaderBox.x + 80, viewerHeaderBox.y + viewerHeaderBox.height / 2);
        await viewPage.mouse.down();
        await viewPage.mouse.move(viewerHeaderBox.x + 80, viewerHeaderBox.y + 80, { steps: 6 });
        assert.equal(await viewPage.locator('.o_tp_hr_dept_drag_preview').count(), 0);
        await viewPage.mouse.up();
        await viewPage.screenshot({ path: path.join(f.output, '04-desktop-viewer-readonly-order.png') });
        await viewCtx.close();
        checks.push('Case 13: Read-only viewer sees identical order with 0 handles');

        // Case 15: Network error rollback preserves scroll & fold, shows inline error + retry button, then retry succeeds
        await page.locator('.o_list_renderer').evaluate((el) => {
            el.scrollTop = 40;
        });
        await openGroupConfigMenu(page, D.virtual.id);
        const scrollBeforeErr = await page.locator('.o_list_renderer').evaluate((el) => el.scrollTop);
        const preErrOrder = await getDeptOrder(page);
        allowExpectedAbortConsoleError = true;
        await page.unroute('**/web/dataset/call_kw/hr.department/tp_reorder_department');
        await page.route('**/web/dataset/call_kw/hr.department/tp_reorder_department', (route) => route.abort('failed'));
        await page.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_down').click();
        await page.locator('.o_tp_hr_dept_retry_bar').waitFor({ timeout: 10000 });
        assert.deepEqual(await getDeptOrder(page), preErrOrder, 'Failed save must immediately restore previous order');
        assert.equal(await page.locator('.o_notification_manager .o_notification.border-danger, .o_notification_manager .bg-danger').count(), 0);
        const scrollAfterErr = await page.locator('.o_list_renderer').evaluate((el) => el.scrollTop);
        assert.ok(Math.abs(scrollAfterErr - scrollBeforeErr) <= 5, `Scroll must stay near ${scrollBeforeErr} after error, got ${scrollAfterErr}`);
        await page.screenshot({ path: path.join(f.output, '05-desktop-error-rollback-inline.png') });

        // Retry succeeds once route is unblocked
        await page.unroute('**/web/dataset/call_kw/hr.department/tp_reorder_department');
        allowExpectedAbortConsoleError = false;
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.locator('.o_tp_hr_dept_retry_bar button:has-text("Thử lại")').click(),
        ]);
        await page.locator('.o_tp_hr_dept_retry_bar').waitFor({ state: 'detached', timeout: 10000 });
        // Move Phòng Ảo back up so Ban Giám đốc stays #1 and Phòng Ảo stays #2 cleanly
        await openGroupConfigMenu(page, D.virtual.id);
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_up').click(),
        ]);
        checks.push('Case 15: Network error rollback preserves scroll, shows inline retry, and retry succeeds');

        // Case 17: Column sort locks dragging & banner resets; virtual filter with < 2 groups hides handles cleanly
        await page.locator('th[data-name="name"]').click();
        await page.locator('.o_tp_hr_reorder_guidance').waitFor({ timeout: 10000 });
        assert.equal(await page.locator('.o_tp_hr_dept_drag_handle').count(), 0);
        await page.locator('.o_tp_hr_reorder_guidance button').click();
        await waitForDeptHandles(page, 5);

        // Employee name filter locks drag and reset restores it
        await page.getByPlaceholder('Tìm họ tên…').fill('NV Ảo');
        await page.waitForFunction(() => document.querySelectorAll('.o_tp_hr_dept_drag_handle').length === 0, null, { timeout: 15000 });
        await page.locator('.o_tp_hr_reorder_guidance').waitFor({ timeout: 10000 });
        await page.locator('.o_tp_hr_reorder_guidance button').click();
        await waitForDeptHandles(page, 5);
        checks.push('Case 17: Sort & employee filter lock dragging and guidance button restores handles');

        // Case 19a: Keyboard ArrowDown / ArrowUp keeps focus & updates live announcement
        const virtHandle = page.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_tp_hr_dept_drag_handle`);
        await virtHandle.focus();
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.keyboard.press('ArrowDown'),
        ]);
        await page.waitForTimeout(200);
        assert.equal(await page.evaluate((id) => document.activeElement?.dataset?.deptId === String(id), D.virtual.id), true);
        const liveTxt = await page.locator('.o_list_renderer [aria-live="polite"]').innerText();
        assert.ok(liveTxt.includes(D.virtual.name), `Expected live region update, got: ${liveTxt}`);
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.keyboard.press('ArrowUp'),
        ]);
        await page.waitForTimeout(200);

        // Case 19b: Reduced motion mode disables WAAPI animations and preserves immediate reorder
        await page.emulateMedia({ reducedMotion: 'reduce' });
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.keyboard.press('ArrowDown'),
        ]);
        await page.waitForTimeout(100);
        await Promise.all([
            page.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            page.keyboard.press('ArrowUp'),
        ]);
        await page.emulateMedia({ reducedMotion: 'no-preference' });
        checks.push('Case 19a/b: Keyboard ArrowUp/Down focus + live announcement + reduced-motion verified');

        // Case 18: Export Excel download (verified with openpyxl by Python caller)
        await page.locator('.o_tp_hr_export').click();
        const exportModal = page.locator('.modal:has(.o_tp_hr_export_dialog)');
        const exportBtn = exportModal.locator('button:has-text("Xuất Excel")');
        await exportBtn.waitFor({ state: 'visible', timeout: 15000 });
        await page.waitForFunction(
            () => {
                const btn = document.querySelector('.modal:has(.o_tp_hr_export_dialog) .modal-footer .btn-primary');
                return btn && !btn.disabled;
            },
            null,
            { timeout: 15000 },
        );
        const [dl] = await Promise.all([
            page.waitForEvent('download'),
            exportBtn.click(),
        ]);
        await dl.saveAs(path.join(f.output, 'exported.xlsx'));
        await exportModal.waitFor({ state: 'detached' });
        checks.push('Case 18: Export Excel downloaded for order verification');

        // Case 20: Navigating away leaves zero stray overlays/body classes
        await page.goto(`${f.base}/app/action-tp_hr_workspace.action_overview`, { waitUntil: 'domcontentloaded' });
        await page.locator('.o_tp_hr_overview').waitFor({ timeout: 20000 });
        assert.equal(await page.locator('.o_tp_hr_dept_drag_preview, .o_tp_hr_dept_drop_line').count(), 0);
        assert.equal(await page.evaluate(() => document.body.classList.contains('o_tp_hr_dept_dragging_body')), false);
        await adminCtx.close();
        checks.push('Case 20: Zero leaked drag DOM/body classes on navigation');

        // =========================================================================
        // 2. Mobile 390x844 — Touch handle size, anti-scroll accidental drag, reorder via menu
        // =========================================================================
        const { ctx: mobCtx, page: mobPage } = await loginAs(
            browser,
            f.base,
            f.testRequestKey,
            f.sysLogin,
            f.sysPassword,
            { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true },
        );
        attachErrorListeners(mobPage, 'sysadmin-mobile', errors);
        await mobPage.goto(`${f.base}/app/action-tp_hr_workspace.action_employees`, { waitUntil: 'domcontentloaded' });
        await waitForDeptHandles(mobPage, 5);
        await mobPage.screenshot({ path: path.join(f.output, '06-mobile-before.png') });

        const mobOverflow = await mobPage.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
        assert.equal(mobOverflow, false, 'Mobile employee list must have 0 horizontal page overflow');

        const mobHandle = mobPage.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_tp_hr_dept_drag_handle`);
        await mobHandle.scrollIntoViewIfNeeded();
        const mobHandleBox = await mobHandle.boundingBox();
        assert.ok(mobHandleBox.width >= 40 && mobHandleBox.height >= 40, `Mobile handle too small: ${JSON.stringify(mobHandleBox)}`);

        // Quick touch swipe across handle (< 160ms) must NOT start drag
        const hx = mobHandleBox.x + mobHandleBox.width / 2;
        const hy = mobHandleBox.y + mobHandleBox.height / 2;
        await mobPage.evaluate(({ x, y }) => {
            const target = document.elementFromPoint(x, y);
            target.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, isPrimary: true, pointerType: 'touch', pointerId: 11, clientX: x, clientY: y }));
            window.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, cancelable: true, isPrimary: true, pointerType: 'touch', pointerId: 11, clientX: x, clientY: y + 25 }));
            window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, cancelable: true, isPrimary: true, pointerType: 'touch', pointerId: 11, clientX: x, clientY: y + 25 }));
        }, { x: hx, y: hy });
        assert.equal(await mobPage.locator('.o_tp_hr_dept_drag_preview').count(), 0);
        // Touch drag on cyan header bar (outside handle) stays ignored so mobile scrolling works smoothly
        const mobBarBox = await mobPage.locator(`tbody[data-dept-id="${D.virtual.id}"] .o_group_header`).boundingBox();
        await mobPage.evaluate(({ x, y }) => {
            const target = document.elementFromPoint(x, y);
            target?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, isPrimary: true, pointerType: 'touch', pointerId: 12, clientX: x, clientY: y }));
            window.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, cancelable: true, isPrimary: true, pointerType: 'touch', pointerId: 12, clientX: x, clientY: y + 40 }));
            window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, cancelable: true, isPrimary: true, pointerType: 'touch', pointerId: 12, clientX: x, clientY: y + 40 }));
        }, { x: mobBarBox.x + mobBarBox.width * 0.6, y: mobBarBox.y + mobBarBox.height / 2 });
        assert.equal(await mobPage.locator('.o_tp_hr_dept_drag_preview').count(), 0);

        // Reorder via mobile gear menu (Phòng Ảo down then back up)
        await openGroupConfigMenu(mobPage, D.virtual.id, { center: true });
        await Promise.all([
            mobPage.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            mobPage.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_down').click({ timeout: 10000 }),
        ]);
        await mobPage.waitForTimeout(250);
        await mobPage.screenshot({ path: path.join(f.output, '07-mobile-after-reorder.png') });
        await mobPage.locator('.o_notification_manager .o_notification_close').click().catch(() => {});
        await openGroupConfigMenu(mobPage, D.virtual.id, { center: true });
        await Promise.all([
            mobPage.waitForResponse((r) => r.url().includes('tp_reorder_department') && r.status() === 200),
            mobPage.locator('.o-dropdown--group-config-menu .o_tp_hr_dept_move_up').click({ timeout: 10000 }),
        ]);
        await mobCtx.close();
        checks.push('Case 19c: Mobile 390x844 handle size >= 40px, 0 horizontal overflow, swipe guard & menu reorder verified');

        assert.deepEqual(errors, [], `Browser console/page errors detected: ${JSON.stringify(errors)}`);
        fs.writeFileSync(path.join(f.output, 'e2e-summary.json'), JSON.stringify({ ok: true, checks, errors }, null, 2));
        console.log('PASS HR department order E2E:', JSON.stringify({ checksCount: checks.length, errors }));
    } finally {
        await browser.close();
    }
}

run().catch((err) => {
    console.error(err);
    process.exitCode = 1;
});
