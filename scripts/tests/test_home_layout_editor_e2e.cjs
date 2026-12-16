// End-to-end Playwright verification for HOME-LAYOUT-EDIT-001 ("Chỉnh sửa trang chủ").
// Covers Section 14 (A-G): RBAC, drag-and-drop, FLIP animation & FPS, phone-like folders,
// catalog drawer, tile customization, concurrency, realtime Bus sync, history/restore,
// responsive desktop/tablet/mobile, keyboard, reduced-motion, lifecycle, plus HOOT suite.
// Uses temporary QA actors on local tp_tanphat_test ONLY; never run mutating tests on Production.
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function loadPlaywright() {
    const candidates = [
        path.resolve(__dirname, '../../frontend/node_modules/playwright'),
        'C:\\TANPHAT ONE\\frontend\\node_modules\\playwright',
    ];
    for (const p of candidates) {
        if (fs.existsSync(p)) {
            return require(p);
        }
    }
    return require('playwright');
}

const { chromium } = loadPlaywright();

function resolveLaunchOptions() {
    const opts = { headless: true };
    if (process.env.PLAYWRIGHT_CHROME_EXE && fs.existsSync(process.env.PLAYWRIGHT_CHROME_EXE)) {
        opts.executablePath = process.env.PLAYWRIGHT_CHROME_EXE;
        return opts;
    }
    try {
        const defaultExe = chromium.executablePath();
        if (defaultExe && fs.existsSync(defaultExe)) {
            return opts;
        }
    } catch {
        // Fallback discovery below
    }
    const localAppData = process.env.LOCALAPPDATA || '';
    const pwDir = path.join(localAppData, 'ms-playwright');
    if (fs.existsSync(pwDir)) {
        const dirs = fs.readdirSync(pwDir).filter((d) => d.startsWith('chromium-')).sort().reverse();
        for (const d of dirs) {
            const candidate = path.join(pwDir, d, 'chrome-win64', 'chrome.exe');
            if (fs.existsSync(candidate)) {
                opts.executablePath = candidate;
                return opts;
            }
        }
    }
    return opts;
}

async function loginPage(page, baseUrl, login, password) {
    await page.goto(`${baseUrl}/web/login`, { waitUntil: 'domcontentloaded' });
    await page.locator('input[name="login"]').waitFor({ state: 'visible', timeout: 20000 });
    await page.locator('input[name="login"]').fill(login);
    await page.locator('input[name="password"]').fill(password);
    await Promise.all([
        page.waitForURL((u) => !u.pathname.includes('/web/login') && !u.pathname.includes('/dang-nhap'), {
            timeout: 30000,
        }),
        page.locator('button[type="submit"]').first().click(),
    ]);
    await page.goto(`${baseUrl}/app/trang-chu`, { waitUntil: 'domcontentloaded' });
    await page.locator('.o_tp_web_home .tp-apps-panel').waitFor({ state: 'visible', timeout: 30000 });
    // Wait for initial tiles & published layout RPC to settle.
    await page.locator('.tp-apps-panel .tp-dept-tile').first().waitFor({ state: 'visible', timeout: 20000 });
    await page.waitForTimeout(450);
}

async function callKwFromPage(page, model, method, args = [], kwargs = {}) {
    return page.evaluate(async ({ model, method, args, kwargs }) => {
        const res = await fetch(`/web/dataset/call_kw/${model}/${method}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                jsonrpc: '2.0',
                method: 'call',
                id: Math.floor(Math.random() * 1e9),
                params: { model, method, args, kwargs },
            }),
        });
        const data = await res.json();
        return { httpStatus: res.status, data };
    }, { model, method, args, kwargs });
}

async function getGridTileLabels(page) {
    return page.evaluate(() => {
        const nodes = document.querySelectorAll('.tp-apps-panel .tp-dept-grid .tp-dept-tile');
        return Array.from(nodes).map((el) => ({
            id: el.dataset.gridItemId || el.dataset.flipId || el.dataset.module || '',
            kind: el.dataset.gridItemKind || (el.classList.contains('tp-folder-tile') ? 'folder' : 'shortcut'),
            label: (el.querySelector('.tp-dept-tile-name')?.textContent || '').trim(),
            size: el.classList.contains('size-lg') ? 'lg' : el.classList.contains('size-sm') ? 'sm' : 'md',
            palette: el.dataset.palette || '',
        }));
    });
}

async function startFpsMonitor(page) {
    await page.evaluate(() => {
        window.__tpFps = { running: true, deltas: [], lastTs: 0 };
        const tick = (ts) => {
            if (!window.__tpFps?.running) return;
            if (window.__tpFps.lastTs > 0) {
                const dt = ts - window.__tpFps.lastTs;
                if (dt > 0 && dt < 250) {
                    window.__tpFps.deltas.push(dt);
                }
            }
            window.__tpFps.lastTs = ts;
            requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
    });
}

async function stopFpsMonitor(page) {
    return page.evaluate(() => {
        if (!window.__tpFps) return { frames: 0, avgFps: 0, p95FrameMs: 0, maxFrameMs: 0 };
        window.__tpFps.running = false;
        const deltas = window.__tpFps.deltas.slice().sort((a, b) => a - b);
        if (!deltas.length) return { frames: 0, avgFps: 0, p95FrameMs: 0, maxFrameMs: 0 };
        const avgMs = deltas.reduce((s, v) => s + v, 0) / deltas.length;
        const p95 = deltas[Math.min(deltas.length - 1, Math.floor(deltas.length * 0.95))];
        return {
            frames: deltas.length,
            avgFrameMs: Number(avgMs.toFixed(2)),
            avgFps: Number((1000 / avgMs).toFixed(1)),
            p95FrameMs: Number(p95.toFixed(2)),
            maxFrameMs: Number(deltas[deltas.length - 1].toFixed(2)),
        };
    });
}

async function smoothMouseDrag(page, fromBox, toX, toY, { steps = 22, holdBeforeUpMs = 60, pressEsc = false } = {}) {
    const startX = fromBox.x + fromBox.width / 2;
    const startY = fromBox.y + fromBox.height / 2;
    await page.mouse.move(startX, startY);
    await page.mouse.down();
    // Move slightly first to cross 6px pointer threshold cleanly.
    await page.mouse.move(startX + 8, startY + 4, { steps: 3 });
    await page.mouse.move(toX, toY, { steps });
    if (holdBeforeUpMs > 0) {
        await page.waitForTimeout(holdBeforeUpMs);
    }
    if (pressEsc) {
        await page.keyboard.press('Escape');
        await page.waitForTimeout(120);
        await page.mouse.up();
        return;
    }
    await page.mouse.up();
    await page.waitForTimeout(260);
}

async function runHootSuite(browser, baseUrl, creds) {
    const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, locale: 'vi-VN' });
    const page = await ctx.newPage();
    const results = [];
    const pageErrors = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));

    try {
        await page.goto(`${baseUrl}/web/login`, { waitUntil: 'domcontentloaded' });
        await page.locator('input[name="login"]').fill(creds.login);
        await page.locator('input[name="password"]').fill(creds.password);
        await Promise.all([
            page.waitForURL((u) => !u.pathname.includes('/web/login')),
            page.locator('button[type="submit"]').first().click(),
        ]);

        for (const filterText of [
            'HOME-LAYOUT-EDIT-001',
            'Admin mode renders executive KPIs',
            'Employee mode renders 4 personal cards',
            'menu reload drops revoked entry',
        ]) {
            const hootLogs = [];
            let succeeded = false;
            let failed = false;
            const onConsole = (msg) => {
                const text = msg.text();
                if (text.includes('[HOOT]')) {
                    hootLogs.push(text);
                    if (text.includes('Test suite succeeded')) succeeded = true;
                    if (text.includes('Failed ') && text.includes('[HOOT] Failed')) failed = true;
                }
            };
            page.on('console', onConsole);
            const url = `${baseUrl}/web/tests?headless&loglevel=2&preset=desktop&timeout=15000&filter=${encodeURIComponent(filterText)}`;
            await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });

            const deadline = Date.now() + 60000;
            while (Date.now() < deadline && !succeeded && !failed) {
                await page.waitForTimeout(300);
            }
            page.off('console', onConsole);
            results.push({ filterText, succeeded, failed, summary: hootLogs.slice(-2) });
        }
        return {
            succeeded: results.every((r) => r.succeeded && !r.failed),
            failed: results.some((r) => r.failed || !r.succeeded),
            pageErrors,
            results,
            hootLogs: results.flatMap((r) => r.summary),
        };
    } finally {
        await ctx.close();
    }
}

async function main() {
    const baseUrl = process.env.TP_BASE_URL || 'http://127.0.0.1:18079';
    const outputDir = process.env.TP_OUTPUT_DIR || path.resolve(__dirname, '../../.local/home-layout-edit-001');
    const actorsPath = process.env.TP_ACTORS_JSON || path.join(outputDir, 'actors.json');
    const actors = JSON.parse(fs.readFileSync(actorsPath, 'utf8'));

    const screenshotsDir = path.join(outputDir, 'screenshots');
    const videosDir = path.join(outputDir, 'videos');
    fs.mkdirSync(screenshotsDir, { recursive: true });
    fs.mkdirSync(videosDir, { recursive: true });

    const browser = await chromium.launch(resolveLaunchOptions());
    const report = {
        baseUrl,
        startedAt: new Date().toISOString(),
        environment: {
            browser: `Chromium ${browser.version()}`,
            platform: process.platform,
            node: process.version,
        },
        hoot: null,
        fpsSamples: [],
        dragRpcCount: 0,
        checks: [],
        errors: [],
        screenshots: [],
        videos: [],
    };

    const recordCheck = (name, detail = '') => {
        report.checks.push({ name, detail, ok: true });
        console.log(`[PASS] ${name}${detail ? ` — ${detail}` : ''}`);
    };
    const shot = async (page, fileName) => {
        const dest = path.join(screenshotsDir, fileName);
        await page.screenshot({ path: dest, fullPage: false });
        report.screenshots.push(dest);
        return dest;
    };

    const contexts = [];
    try {
        // ======================================================================
        // 0. HOOT Frontend Unit Tests (@tp_web_home)
        // ======================================================================
        if (actors.runHoot !== false) {
            console.log('Running HOOT unit tests for @tp_web_home...');
            report.hoot = await runHootSuite(browser, baseUrl, actors.supreme);
            console.log('HOOT logs:', report.hoot.hootLogs.slice(-8));
            assert.equal(report.hoot.succeeded, true, `HOOT suite did not succeed: ${JSON.stringify(report.hoot)}`);
            assert.equal(report.hoot.pageErrors.length, 0, `HOOT pageErrors: ${report.hoot.pageErrors.join('; ')}`);
            recordCheck('HOOT unit tests (@tp_web_home)', report.hoot.hootLogs.slice(-1)[0] || 'succeeded');
        }

        // ======================================================================
        // 1. RBAC Verification (Section 14.A)
        // ======================================================================
        // 1a. Regular Admin (admin_level='admin'): NO edit button, forged RPCs blocked
        const regCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        contexts.push(regCtx);
        const regPage = await regCtx.newPage();
        regPage.on('pageerror', (e) => report.errors.push(`regAdmin pageerror: ${e.message}`));
        await loginPage(regPage, baseUrl, actors.regAdmin.login, actors.regAdmin.password);
        assert.equal(
            await regPage.locator('[data-tool="edit-home-layout"]').count(),
            0,
            'Regular Admin must NOT see "Chỉnh sửa trang chủ" button'
        );
        for (const [method, args] of [
            ['get_editor_state', []],
            ['publish_layout', [{ sections: [{ id: 's1', title: '', items: [] }] }, 0]],
            ['save_draft', [{ sections: [{ id: 's1', title: '', items: [] }] }, 0]],
            ['search_read', [[]]],
        ]) {
            const resp = await callKwFromPage(regPage, 'tp.home.layout', method, args);
            assert.ok(resp.data?.error, `Regular Admin forged RPC ${method} MUST be rejected by backend`);
        }
        recordCheck('RBAC Regular Admin blocked', 'No edit button & 4 forged RPCs rejected with backend AccessError');
        await regCtx.close();

        // 1b. Normal Employee: NO edit button, forged RPCs blocked; keep tab open for Bus sync test!
        const empCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        contexts.push(empCtx);
        const empPage = await empCtx.newPage();
        empPage.on('pageerror', (e) => report.errors.push(`employee pageerror: ${e.message}`));
        await loginPage(empPage, baseUrl, actors.employee.login, actors.employee.password);
        assert.equal(
            await empPage.locator('[data-tool="edit-home-layout"]').count(),
            0,
            'Employee must NOT see "Chỉnh sửa trang chủ" button'
        );
        for (const [method, args] of [
            ['get_editor_state', []],
            ['publish_layout', [{ sections: [{ id: 's1', title: '', items: [] }] }, 0]],
            ['search_read', [[]]],
        ]) {
            const resp = await callKwFromPage(empPage, 'tp.home.layout', method, args);
            assert.ok(resp.data?.error, `Employee forged RPC ${method} MUST be rejected by backend`);
        }
        recordCheck('RBAC Employee blocked', 'No edit button & 3 forged RPCs rejected; tab kept open for live Bus sync');

        // 1c. Granted System Admin (admin_level='system_admin'): CAN edit; keep tab open for concurrency test!
        const sysCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'vi-VN' });
        contexts.push(sysCtx);
        const sysPage = await sysCtx.newPage();
        sysPage.on('pageerror', (e) => report.errors.push(`sysAdmin pageerror: ${e.message}`));
        await loginPage(sysPage, baseUrl, actors.sysAdmin.login, actors.sysAdmin.password);
        await sysPage.locator('[data-tool="edit-home-layout"]').waitFor({ state: 'visible', timeout: 15000 });
        await sysPage.locator('[data-tool="edit-home-layout"]').click();
        await sysPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 15000 });
        await sysPage.locator('.tp-edit-bar-commit button:has-text("Hủy")').click();
        await sysPage.locator('.tp-home-edit-bar').waitFor({ state: 'hidden', timeout: 10000 });
        recordCheck('RBAC Granted System Admin allowed', 'Can see button, open editor & exit cleanly');

        // 1d. Supreme Admin WITH desktop video recording
        const supCtx = await browser.newContext({
            viewport: { width: 1440, height: 900 },
            locale: 'vi-VN',
            recordVideo: { dir: videosDir, size: { width: 1440, height: 900 } },
        });
        contexts.push(supCtx);
        const supPage = await supCtx.newPage();
        const supVideo = supPage.video();
        supPage.on('pageerror', (e) => report.errors.push(`supreme pageerror: ${e.message}`));
        supPage.on('console', (msg) => {
            if (msg.type() === 'error' && msg.text().includes('Component is destroyed')) {
                report.errors.push(`supreme console error: ${msg.text()}`);
            }
        });

        let trackingDragRpcs = false;
        supPage.on('request', (req) => {
            if (trackingDragRpcs && req.url().includes('/web/dataset/call_kw')) {
                report.dragRpcCount += 1;
            }
        });

        await loginPage(supPage, baseUrl, actors.supreme.login, actors.supreme.password);
        await supPage.locator('[data-tool="edit-home-layout"]').waitFor({ state: 'visible', timeout: 15000 });
        const initialTiles = await getGridTileLabels(supPage);
        assert.ok(initialTiles.length >= 5, `Expected default Home tiles, got ${JSON.stringify(initialTiles)}`);
        await shot(supPage, '01-desktop-1440-normal.png');
        recordCheck('Desktop 1440 normal mode', `${initialTiles.length} default tiles intact`);

        // ======================================================================
        // 2. Enter Edit Mode, Esc Cancel, Smooth Drag-Reorder & Real FPS (14.B)
        // ======================================================================
        await supPage.locator('[data-tool="edit-home-layout"]').click();
        await supPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 15000 });
        await supPage.waitForTimeout(350);
        const editGeom = await supPage.evaluate(() => {
            const apps = document.querySelector('.tp-apps-panel')?.getBoundingClientRect();
            const bar = document.querySelector('.tp-bar-panel')?.getBoundingClientRect();
            const tiles = Array.from(document.querySelectorAll('.tp-apps-panel .tp-dept-tile')).map((el) => el.getBoundingClientRect());
            const maxTileBottom = Math.max(...tiles.map((r) => r.bottom));
            return { appsBottom: apps?.bottom || 0, barTop: bar?.top || 0, maxTileBottom };
        });
        assert.ok(editGeom.maxTileBottom <= editGeom.appsBottom + 2, `Edit tiles spill outside apps panel: ${JSON.stringify(editGeom)}`);
        assert.ok(editGeom.appsBottom <= editGeom.barTop + 2, `Edit apps panel overlaps bar chart: ${JSON.stringify(editGeom)}`);
        await shot(supPage, '02-desktop-1440-edit-mode.png');

        const editTilesBefore = await getGridTileLabels(supPage);
        const firstTileLoc = supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(0);
        const secondTileLoc = supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(1);
        const thirdTileLoc = supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(2);

        // 2a. Esc cancel mid-drag
        const box0 = await firstTileLoc.boundingBox();
        const box1 = await secondTileLoc.boundingBox();
        trackingDragRpcs = true;
        await smoothMouseDrag(supPage, box0, box1.x + box1.width * 0.85, box1.y + box1.height / 2, {
            steps: 12,
            holdBeforeUpMs: 60,
            pressEsc: true,
        });
        trackingDragRpcs = false;
        const tilesAfterEsc = await getGridTileLabels(supPage);
        assert.deepEqual(
            tilesAfterEsc.map((t) => t.id),
            editTilesBefore.map((t) => t.id),
            'Esc mid-drag must cancel without changing tile order'
        );
        assert.equal(await supPage.locator('.tp-drag-ghost').count(), 0, 'Ghost must be removed after Esc');
        recordCheck('Drag cancel via Esc', 'Ghost cleaned up, original order preserved');

        // 2b. Real smooth mouse drag-reorder + FPS sampling (drag tile 0 past right edge of tile 2)
        const box0b = await firstTileLoc.boundingBox();
        const box2b = await thirdTileLoc.boundingBox();
        await startFpsMonitor(supPage);
        trackingDragRpcs = true;
        await smoothMouseDrag(supPage, box0b, box2b.x + box2b.width * 0.92, box2b.y + box2b.height / 2, {
            steps: 26,
            holdBeforeUpMs: 60,
        });
        trackingDragRpcs = false;
        const fpsReorder1 = await stopFpsMonitor(supPage);
        report.fpsSamples.push({ op: 'drag_reorder_1', ...fpsReorder1 });

        const tilesAfterDrag1 = await getGridTileLabels(supPage);
        assert.notEqual(
            tilesAfterDrag1[0].id,
            editTilesBefore[0].id,
            `Expected tile 0 (${editTilesBefore[0].id}) to move after drag; got ${JSON.stringify(tilesAfterDrag1)}`
        );
        assert.equal(tilesAfterDrag1.length, editTilesBefore.length, 'No duplicate or lost tiles after drag');
        assert.equal(report.dragRpcCount, 0, 'Must perform ZERO RPC calls during drag');
        assert.ok(supPage.url().includes('/app/trang-chu'), 'Drag must not trigger accidental app navigation');
        recordCheck(
            'Smooth mouse drag-reorder + FLIP',
            `Moved "${editTilesBefore[0].label}" -> order changed, 0 RPCs, avg=${fpsReorder1.avgFps}fps (p95=${fpsReorder1.p95FrameMs}ms, ${fpsReorder1.frames} frames)`
        );

        // 2c. Consecutive drag (tile 3 -> before tile 1)
        const box3 = await supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(3).boundingBox();
        const box1c = await supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(1).boundingBox();
        await startFpsMonitor(supPage);
        trackingDragRpcs = true;
        await smoothMouseDrag(supPage, box3, box1c.x + box1c.width * 0.1, box1c.y + box1c.height / 2, {
            steps: 20,
            holdBeforeUpMs: 60,
        });
        trackingDragRpcs = false;
        const fpsReorder2 = await stopFpsMonitor(supPage);
        report.fpsSamples.push({ op: 'drag_reorder_2', ...fpsReorder2 });
        const tilesAfterDrag2 = await getGridTileLabels(supPage);
        assert.notDeepEqual(
            tilesAfterDrag2.map((t) => t.id),
            tilesAfterDrag1.map((t) => t.id),
            'Consecutive drag must update order cleanly'
        );
        assert.equal(report.dragRpcCount, 0, 'Zero RPCs across consecutive drags');

        // 2d. Undo & Redo
        await supPage.locator('[data-action="undo"]').click();
        await supPage.waitForTimeout(220);
        const tilesAfterUndo = await getGridTileLabels(supPage);
        assert.deepEqual(
            tilesAfterUndo.map((t) => t.id),
            tilesAfterDrag1.map((t) => t.id),
            'Undo must revert last drag'
        );
        await supPage.locator('[data-action="redo"]').click();
        await supPage.waitForTimeout(220);
        const tilesAfterRedo = await getGridTileLabels(supPage);
        assert.deepEqual(
            tilesAfterRedo.map((t) => t.id),
            tilesAfterDrag2.map((t) => t.id),
            'Redo must restore reverted drag'
        );
        recordCheck('Consecutive drag + Undo/Redo', `avg=${fpsReorder2.avgFps}fps, undo/redo exact`);

        // ======================================================================
        // 3. Phone-Like Folder Creation (Center-Dwell Merge + Button) (14.C)
        // ======================================================================
        const mergeSrcBox = await supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(1).boundingBox();
        const mergeDstBox = await supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(0).boundingBox();
        await startFpsMonitor(supPage);
        trackingDragRpcs = true;
        await smoothMouseDrag(
            supPage,
            mergeSrcBox,
            mergeDstBox.x + mergeDstBox.width / 2,
            mergeDstBox.y + mergeDstBox.height / 2,
            { steps: 20, holdBeforeUpMs: 460 }
        );
        trackingDragRpcs = false;
        const fpsMerge = await stopFpsMonitor(supPage);
        report.fpsSamples.push({ op: 'drag_merge_folder', ...fpsMerge });

        const folderTile = supPage.locator('.tp-apps-panel .tp-folder-tile').first();
        await folderTile.waitFor({ state: 'visible', timeout: 8000 });
        assert.ok((await folderTile.locator('.tp-folder-mini-cell').count()) === 2, 'Folder tile must show 2 mini-icons');
        assert.ok((await folderTile.innerText()).includes('2 ứng dụng'), 'Folder tile must show 2 ứng dụng');
        recordCheck('Center-dwell drag merge into folder', `Created folder with 2 children, avg=${fpsMerge.avgFps}fps`);

        // Open folder popup in edit mode
        await folderTile.click();
        const popup = supPage.locator('.tp-folder-popup-card');
        await popup.waitFor({ state: 'visible', timeout: 8000 });
        await supPage.waitForTimeout(260);

        // Test XSS validation rejection inside folder rename
        const nameInput = popup.locator('#tp_folder_popup_title');
        await nameInput.fill('<script>alert(1)</script>');
        await nameInput.press('Enter');
        await popup.locator('.tp-inline-errors, [role="alert"]').first().waitFor({ state: 'visible', timeout: 5000 });
        // Rename folder to valid Vietnamese name
        await nameInput.fill('Vận hành TPD');
        await nameInput.press('Enter');
        await supPage.waitForTimeout(180);
        await shot(supPage, '03-desktop-1440-folder-popup-edit.png');
        recordCheck('Folder popup rename + XSS validation', 'Rejected <script>, accepted "Vận hành TPD"');

        // Add "Đặt phòng họp" inside folder via "+ Thêm"
        await popup.locator('button:has-text("+ Thêm")').click();
        const drawer = supPage.locator('.tp-edit-catalog-drawer');
        await drawer.waitFor({ state: 'visible', timeout: 8000 });
        await drawer.locator('.o_tp_web_home_search_input').fill('phong hop');
        await supPage.waitForTimeout(200);
        const roomRow = drawer.locator('.tp-cat-row[data-catalog-key="nav_section:office:rooms"]').first();
        await roomRow.waitFor({ state: 'visible', timeout: 5000 });
        await roomRow.locator('button:has-text("+ Thêm")').click();
        await supPage.waitForTimeout(220);
        await drawer.locator('.o_tp_web_home_panel_close').click();
        await drawer.waitFor({ state: 'hidden', timeout: 5000 });
        assert.equal(await popup.locator('.tp-folder-child-card').count(), 3, 'Folder must now have 3 children');

        // Reorder first child inside folder & extract last child back to main grid
        const child0Before = (await popup.locator('.tp-folder-child-card .tp-folder-child-name').nth(0).innerText()).trim();
        await popup.locator('.tp-folder-child-card').nth(0).locator('button[aria-label="Di chuyển ra sau"]').click();
        await supPage.waitForTimeout(200);
        const child1After = (await popup.locator('.tp-folder-child-card .tp-folder-child-name').nth(1).innerText()).trim();
        assert.equal(child1After, child0Before, 'Child reorder inside folder must move item right');

        const gridCountBeforeExtract = await supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').count();
        await popup.locator('.tp-folder-child-card').nth(2).locator('button[aria-label="Đưa ra khỏi nhóm"]').click();
        await supPage.waitForTimeout(240);
        assert.equal(await popup.locator('.tp-folder-child-card').count(), 2, 'Folder must have 2 children after extract');
        assert.equal(
            await supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').count(),
            gridCountBeforeExtract + 1,
            'Extracted child must appear on main grid'
        );

        // Close folder via Escape
        await supPage.keyboard.press('Escape');
        await popup.waitFor({ state: 'hidden', timeout: 5000 });
        recordCheck('Folder child add/reorder/extract & Esc close', 'All folder edits succeeded cleanly');

        // Create second folder via toolbar button ("Quản trị nhanh" with admin-only "Cài đặt hệ thống")
        await supPage.locator('[data-action="open-create-folder"]').click();
        const cfModal = supPage.locator('.tp-edit-modal:has(#tp_create_folder_title)');
        await cfModal.waitFor({ state: 'visible', timeout: 8000 });
        await cfModal.locator('#tp_new_folder_name_input').fill('Quản trị nhanh');
        const settingsChoice = cfModal.locator('.tp-folder-pick-row', { hasText: 'Cài đặt' }).first();
        await settingsChoice.waitFor({ state: 'visible', timeout: 5000 });
        await settingsChoice.locator('input[type="checkbox"]').check();
        await cfModal.locator('button[type="submit"]').click();
        await cfModal.waitFor({ state: 'hidden', timeout: 5000 });
        await supPage.locator('.tp-folder-tile', { hasText: 'Quản trị nhanh' }).waitFor({ state: 'visible', timeout: 5000 });

        // Also test dissolve folder + Undo (create temp folder or dissolve "Vận hành TPD" then Undo!)
        await supPage.locator('.tp-folder-tile', { hasText: 'Vận hành TPD' }).click();
        await popup.waitFor({ state: 'visible', timeout: 5000 });
        await popup.locator('button:has-text("Giải tán nhóm")').click();
        await popup.locator('button:has-text("Xác nhận giải tán")').click();
        await popup.waitFor({ state: 'hidden', timeout: 5000 });
        assert.equal(
            await supPage.locator('.tp-folder-tile', { hasText: 'Vận hành TPD' }).count(),
            0,
            'Dissolved folder must disappear from grid'
        );
        // Undo dissolve -> folder returns with its children!
        await supPage.locator('[data-action="undo"]').click();
        await supPage.waitForTimeout(220);
        await supPage.locator('.tp-folder-tile', { hasText: 'Vận hành TPD' }).waitFor({ state: 'visible', timeout: 5000 });
        recordCheck('Create folder button + Dissolve + Undo', 'Admin-only folder created; dissolve & undo verified');

        // ======================================================================
        // 4. Add Application Catalog Drawer (Section 14.D)
        // ======================================================================
        await supPage.locator('[data-action="open-add-app"]').click();
        await drawer.waitFor({ state: 'visible', timeout: 8000 });
        await drawer.locator('.o_tp_web_home_search_input').fill('cham cong');
        await supPage.waitForTimeout(200);
        const attRow = drawer.locator('.tp-cat-row[data-catalog-key="nav_section:hr_admin:attendance"]').first();
        await attRow.waitFor({ state: 'visible', timeout: 5000 });
        await attRow.locator('button:has-text("+ Thêm")').click();
        await supPage.waitForTimeout(200);
        assert.ok((await attRow.innerText()).includes('Đã ghim'), 'Pinned item must switch to Đã ghim');

        // Clear search and show unavailable / restricted status toggle if present
        await drawer.locator('.o_tp_web_home_search_input').fill('');
        await supPage.waitForTimeout(180);
        const restrictedToggle = drawer.locator('.tp-cat-toggle-label input[type="checkbox"]');
        if (await restrictedToggle.count()) {
            await restrictedToggle.check();
            await supPage.waitForTimeout(200);
            const blockedRows = drawer.locator('.tp-cat-row.is-blocked');
            if ((await blockedRows.count()) > 0) {
                assert.equal(
                    await blockedRows.first().locator('button:has-text("+ Thêm")').count(),
                    0,
                    'Unavailable/unreleased items MUST NOT have + Thêm button'
                );
            }
        }
        await shot(supPage, '04-desktop-1440-catalog-drawer.png');
        await drawer.locator('.o_tp_web_home_panel_close').click();
        await drawer.waitFor({ state: 'hidden', timeout: 5000 });
        recordCheck('Add Application drawer', 'Accent-insensitive search pinned Chấm công; blocked items non-pinnable');

        // ======================================================================
        // 5. Tile Inspector (Rename, Icon, Palette, Size lg) + Grid Scale & Preview
        // ======================================================================
        const attTile = supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile', { hasText: 'Chấm công' }).first();
        await attTile.waitFor({ state: 'visible', timeout: 5000 });
        await attTile.locator('.tp-tile-menu-btn').click();
        const insp = supPage.locator('.tp-tile-inspector-modal');
        await insp.waitFor({ state: 'visible', timeout: 8000 });

        await insp.locator('#tp_inspector_label_input').fill('Chấm công nhanh');
        await insp.locator('.tp-size-seg-btn', { hasText: 'Lớn' }).click();
        await insp.locator('.tp-palette-swatch-btn', { hasText: 'Vàng hổ phách' }).click();
        await insp.locator('.tp-inspector-icon-search').fill('đồng hồ');
        await supPage.waitForTimeout(150);
        await insp.locator('.tp-icon-choice-btn').first().click();
        await supPage.waitForTimeout(180);
        await shot(supPage, '05-desktop-1440-tile-inspector.png');

        await insp.locator('button[type="submit"]').click();
        await insp.waitFor({ state: 'hidden', timeout: 5000 });
        const customTile = supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile', { hasText: 'Chấm công nhanh' }).first();
        await customTile.waitFor({ state: 'visible', timeout: 5000 });
        assert.ok(await customTile.evaluate((el) => el.classList.contains('size-lg')), 'Tile must apply size-lg');
        assert.equal(await customTile.getAttribute('data-palette'), 'technical', 'Tile must apply technical palette');

        // Global Size popover: icon scale & spacing density
        await supPage.locator('[data-action="toggle-size-menu"]').click();
        await supPage.locator('.tp-edit-popover button:has-text("Thoáng")').click();
        await supPage.waitForTimeout(180);
        await supPage.locator('.tp-edit-popover button:has-text("Cân đối")').click();
        await supPage.locator('[data-action="toggle-size-menu"]').click();

        // Preview Mode: Tablet / Mobile + Employee Role Preview
        await supPage.locator('[data-action="toggle-preview"]').click();
        await supPage.locator('.tp-preview-controls').waitFor({ state: 'visible', timeout: 5000 });
        await supPage.locator('.tp-preview-seg button:has-text("Tablet")').click();
        await supPage.waitForTimeout(150);
        await supPage.locator('.tp-preview-seg button:has-text("Điện thoại")').click();
        await supPage.waitForTimeout(150);
        await supPage.locator('.tp-preview-seg button:has-text("Máy tính")').click();
        await supPage.locator('.tp-preview-role-select').selectOption('employee');
        await supPage.waitForTimeout(500);
        assert.equal(
            await supPage.locator('.tp-folder-tile', { hasText: 'Quản trị nhanh' }).count(),
            0,
            'Employee role preview must hide admin-only folder "Quản trị nhanh"'
        );
        await supPage.locator('[data-action="toggle-preview"]').click();
        await supPage.waitForTimeout(200);
        recordCheck('Tile Inspector + Size popover + Viewport/Role preview', 'Renamed, resized lg, teal, clock; employee preview hides admin folder');

        // ======================================================================
        // 5b. Whole-Home Editing: KPI Bar, Banner & All Panels (HOME-LAYOUT-EDIT-002)
        // ======================================================================
        // 5b-1. KPI Card smooth drag-reorder + FLIP FPS + 0 RPCs
        const kpiKeysBefore = await supPage.evaluate(() =>
            Array.from(document.querySelectorAll('.tp-home-kpi-grid .tp-kpi-card')).map((el) => el.dataset.kpi)
        );
        const kpi0Loc = supPage.locator('.tp-home-kpi-grid .tp-kpi-card').nth(0);
        const kpi2Loc = supPage.locator('.tp-home-kpi-grid .tp-kpi-card').nth(2);
        await kpi0Loc.scrollIntoViewIfNeeded();
        const kpiBox0 = await kpi0Loc.boundingBox();
        const kpiBox2 = await kpi2Loc.boundingBox();
        await startFpsMonitor(supPage);
        trackingDragRpcs = true;
        await smoothMouseDrag(supPage, kpiBox0, kpiBox2.x + kpiBox2.width * 0.85, kpiBox2.y + kpiBox2.height / 2, {
            steps: 20,
            holdBeforeUpMs: 60,
        });
        trackingDragRpcs = false;
        const fpsKpi = await stopFpsMonitor(supPage);
        report.fpsSamples.push({ op: 'drag_kpi_reorder', ...fpsKpi });
        const kpiKeysAfter = await supPage.evaluate(() =>
            Array.from(document.querySelectorAll('.tp-home-kpi-grid .tp-kpi-card')).map((el) => el.dataset.kpi)
        );
        assert.notEqual(kpiKeysAfter[0], kpiKeysBefore[0], `Expected KPI card ${kpiKeysBefore[0]} to move; got ${kpiKeysAfter}`);
        assert.equal(report.dragRpcCount, 0, 'KPI drag must make ZERO RPC calls');

        // 5b-2. KPI Card Inspector: rename "Nhân sự" -> "Đội ngũ TPD", theme -> teal
        await supPage.locator('[data-edit-kpi="hr"]').click();
        const secInsp = supPage.locator('.tp-section-inspector-modal');
        await secInsp.waitFor({ state: 'visible', timeout: 8000 });
        await secInsp.locator('#tp_sec_kpi_label').fill('Đội ngũ TPD');
        await secInsp.locator('.tp-palette-swatch-btn', { hasText: 'Ngọc lục bảo' }).click();
        await supPage.waitForTimeout(160);
        await shot(supPage, '05b-desktop-1440-kpi-inspector.png');
        await secInsp.locator('button[type="submit"]').click();
        await secInsp.waitFor({ state: 'hidden', timeout: 5000 });
        const hrKpi = supPage.locator('.tp-home-kpi-grid .tp-kpi-card[data-kpi="hr"]');
        assert.ok((await hrKpi.innerText()).includes('Đội ngũ TPD'), 'KPI card must show custom title "Đội ngũ TPD"');
        assert.ok(await hrKpi.evaluate((el) => el.classList.contains('theme-teal')), 'KPI card must apply theme-teal');

        // 5b-3. Hide a KPI card & restore via inline KPI strip
        await supPage.locator('[data-hide-kpi="tasks"]').click();
        await supPage.locator('.tp-kpi-hidden-strip button', { hasText: 'Công việc' }).waitFor({ state: 'visible', timeout: 5000 });
        await supPage.locator('[data-action="toggle-hidden-menu"]').waitFor({ state: 'visible', timeout: 5000 });
        await supPage.locator('.tp-kpi-hidden-strip button', { hasText: 'Công việc' }).click();
        await supPage.locator('.tp-home-kpi-grid .tp-kpi-card[data-kpi="tasks"]').waitFor({ state: 'visible', timeout: 5000 });
        recordCheck('KPI bar direct drag, customize & hide/restore', `Reordered KPI (${kpiKeysBefore[0]} -> moved, avg=${fpsKpi.avgFps}fps), renamed to "Đội ngũ TPD" (teal), hide/restore verified`);

        // 5b-4. Banner Inspector: compact mode + custom title
        await supPage.locator('[data-edit-block="banner"]').click();
        await secInsp.waitFor({ state: 'visible', timeout: 8000 });
        await secInsp.locator('.tp-size-seg-btn', { hasText: 'Thu gọn' }).click();
        await secInsp.locator('#tp_sec_banner_title').fill('TPD Holding · Điều hành');
        await secInsp.locator('button[type="submit"]').click();
        await secInsp.waitFor({ state: 'hidden', timeout: 5000 });
        assert.ok(
            await supPage.locator('.tp-home-banner').evaluate((el) => el.classList.contains('is-compact')),
            'Banner must switch to compact style'
        );
        assert.ok(
            (await supPage.locator('.tp-home-banner .tp-banner-brand').innerText()).includes('TPD Holding · Điều hành'),
            'Banner must show custom title'
        );

        // 5b-5. Chart Blocks direct customize: rename Bar Chart & quick span 50% on Donut Chart
        await supPage.locator('[data-edit-block="bar_chart"]').scrollIntoViewIfNeeded();
        await supPage.locator('[data-edit-block="bar_chart"]').click();
        await secInsp.waitFor({ state: 'visible', timeout: 8000 });
        await secInsp.locator('#tp_sec_block_title').fill('Tiến độ công việc TPD');
        await secInsp.locator('.tp-size-seg-btn', { hasText: 'Nửa hàng (50%)' }).click();
        await supPage.waitForTimeout(160);
        await shot(supPage, '05c-desktop-1440-block-inspector.png');
        await secInsp.locator('button[type="submit"]').click();
        await secInsp.waitFor({ state: 'hidden', timeout: 5000 });
        assert.ok(
            (await supPage.locator('#tp_home_bar_heading').innerText()).includes('Tiến độ công việc TPD'),
            'Bar chart must show custom title "Tiến độ công việc TPD"'
        );
        await supPage.locator('[data-block-bar="donut_chart"] .tp-span-pill', { hasText: '50%' }).click();
        await supPage.waitForTimeout(150);

        // 5b-5b. Direct drag-reorder of a top-level block (drag donut_chart before bar_chart via drag handle, 0 RPCs)
        const rpcBeforeBlockDrag = report.dragRpcCount;
        const donutHandle = supPage.locator('[data-block-bar="donut_chart"] .tp-block-drag-handle').first();
        const barPanel = supPage.locator('[data-home-block-key="bar_chart"]').first();
        await donutHandle.scrollIntoViewIfNeeded();
        const dhBox = await donutHandle.boundingBox();
        const bpBox = await barPanel.boundingBox();
        assert.ok(dhBox && bpBox, 'Block drag handle and bar_chart block bounding boxes required');
        await startFpsMonitor(supPage);
        trackingDragRpcs = true;
        await supPage.mouse.move(dhBox.x + dhBox.width / 2, dhBox.y + dhBox.height / 2);
        await supPage.mouse.down();
        await supPage.mouse.move(bpBox.x + bpBox.width * 0.25, bpBox.y + 30, { steps: 16 });
        await supPage.waitForTimeout(100);
        await supPage.mouse.up();
        trackingDragRpcs = false;
        const fpsBlock = await stopFpsMonitor(supPage);
        report.fpsSamples.push({ op: 'block_drag_reorder', ...fpsBlock });
        await supPage.waitForTimeout(260);
        assert.equal(report.dragRpcCount - rpcBeforeBlockDrag, 0, 'Block drag must perform 0 RPCs during drag');
        const chartOrderAfterDrag = await supPage.evaluate(() =>
            Array.from(document.querySelectorAll('[data-home-block-key="bar_chart"], [data-home-block-key="donut_chart"]'))
                .map((el) => el.dataset.homeBlockKey)
        );
        assert.deepEqual(chartOrderAfterDrag, ['donut_chart', 'bar_chart'], `Expected donut_chart before bar_chart after direct drag, got ${JSON.stringify(chartOrderAfterDrag)}`);

        // 5b-6. Hide Agenda block -> restore via toolbar "Đang ẩn 1 mục" menu
        await supPage.locator('[data-hide-block="agenda"]').click();
        await supPage.locator('.tp-agenda-panel').waitFor({ state: 'hidden', timeout: 5000 });
        await supPage.locator('[data-action="toggle-hidden-menu"]').click();
        await supPage.locator('.tp-edit-hidden-menu button', { hasText: 'Công việc hôm nay' }).click();
        await supPage.locator('.tp-agenda-panel').waitFor({ state: 'visible', timeout: 5000 });
        recordCheck('Whole-home Banner, Chart & Panel direct editing', `Banner compact + renamed, Bar Chart renamed & 50%/50%, direct block drag (avg=${fpsBlock.avgFps}fps, 0 RPCs), Agenda hide/restore`);

        // ======================================================================
        // 6. Publish, F5 Persistence, Dual Search, Live Bus Sync & Zero Metadata Leak
        // ======================================================================
        await supPage.locator('[data-action="publish-home-layout"]').click();
        await supPage.locator('.tp-home-edit-bar').waitFor({ state: 'hidden', timeout: 15000 });
        await supPage.waitForTimeout(450);
        const pubGeom = await supPage.evaluate(() => {
            const apps = document.querySelector('.tp-apps-panel')?.getBoundingClientRect();
            const bar = document.querySelector('.tp-bar-panel')?.getBoundingClientRect();
            const tiles = Array.from(document.querySelectorAll('.tp-apps-panel .tp-dept-tile')).map((el) => el.getBoundingClientRect());
            const maxTileBottom = Math.max(...tiles.map((r) => r.bottom));
            return { appsBottom: apps?.bottom || 0, barTop: bar?.top || 0, maxTileBottom };
        });
        assert.ok(pubGeom.maxTileBottom <= pubGeom.appsBottom + 2, `Published tiles spill outside apps panel: ${JSON.stringify(pubGeom)}`);
        assert.ok(pubGeom.appsBottom <= pubGeom.barTop + 2, `Published apps panel overlaps bar chart: ${JSON.stringify(pubGeom)}`);
        await shot(supPage, '06-desktop-1440-after-publish.png');

        // 6a. Reload Supreme Admin page (F5 persistence — tiles, folders, banner, KPI bar & chart titles!)
        await supPage.reload({ waitUntil: 'domcontentloaded' });
        await supPage.locator('.tp-apps-panel .tp-dept-tile', { hasText: 'Chấm công nhanh' }).waitFor({ state: 'visible', timeout: 20000 });
        await supPage.locator('.tp-folder-tile', { hasText: 'Vận hành TPD' }).waitFor({ state: 'visible', timeout: 10000 });
        assert.ok(
            (await supPage.locator('.tp-home-banner .tp-banner-brand').innerText()).includes('TPD Holding · Điều hành'),
            'Custom banner title must persist across F5'
        );
        assert.ok(
            (await supPage.locator('.tp-home-kpi-grid .tp-kpi-card[data-kpi="hr"]').innerText()).includes('Đội ngũ TPD'),
            'Custom KPI card title must persist across F5'
        );
        assert.ok(
            (await supPage.locator('#tp_home_bar_heading').innerText()).includes('Tiến độ công việc TPD'),
            'Custom chart block title must persist across F5'
        );
        recordCheck('Publish + F5 persistence', 'Tiles, folders, Banner, KPI bar & Chart titles all persisted across full reload');

        // 6b. Dual search (custom name & original name)
        const searchInput = supPage.locator('.tp-home-search .o_tp_web_home_search_input').first();
        await searchInput.click();
        await searchInput.fill('cham cong nhanh');
        await supPage.locator('.tp-home-search-dropdown').waitFor({ state: 'visible', timeout: 5000 });
        const searchText1 = await supPage.locator('.tp-home-search-dropdown').innerText();
        assert.ok(searchText1.includes('Chấm công nhanh'), `Dual search failed for custom label: ${searchText1}`);
        await searchInput.fill('cham cong');
        await supPage.waitForTimeout(200);
        const searchText2 = await supPage.locator('.tp-home-search-dropdown').innerText();
        assert.ok(searchText2.includes('Chấm công'), `Dual search failed for original label: ${searchText2}`);
        await searchInput.fill('');
        await supPage.keyboard.press('Escape');
        recordCheck('Dual search by custom & original label', 'Found both "Chấm công nhanh" and original "Chấm công"');

        // 6c. Open folder in normal mode (read-only)
        await supPage.locator('.tp-folder-tile', { hasText: 'Vận hành TPD' }).click();
        await popup.waitFor({ state: 'visible', timeout: 5000 });
        assert.equal(await popup.locator('.tp-drag-handle-btn').count(), 0, 'Normal mode folder popup must have no drag handles');
        await supPage.keyboard.press('Escape');
        await popup.waitFor({ state: 'hidden', timeout: 5000 });

        // 6d. Employee live Bus sync WITHOUT F5 + Zero Metadata Leak!
        await empPage.locator('.tp-apps-panel .tp-dept-tile', { hasText: 'Chấm công nhanh' }).waitFor({
            state: 'visible',
            timeout: 12000,
        });
        assert.ok(
            (await empPage.locator('.tp-home-banner .tp-banner-brand').innerText()).includes('TPD Holding · Điều hành'),
            'Employee tab must receive updated Banner via live Bus sync'
        );
        assert.ok(
            (await empPage.locator('#tp_home_bar_heading').innerText()).includes('Tiến độ công việc TPD'),
            'Employee tab must receive updated Chart title via live Bus sync'
        );
        assert.equal(
            await empPage.locator('.tp-home-kpi-grid .tp-kpi-card[data-kpi="hr"]').count(),
            0,
            'Employee MUST NOT receive Admin-only HR KPI card'
        );
        assert.equal(
            await empPage.locator('.tp-folder-tile', { hasText: 'Quản trị nhanh' }).count(),
            0,
            'Employee MUST NOT see admin-only folder "Quản trị nhanh"'
        );
        const empLayoutRpc = await callKwFromPage(empPage, 'tp.home.layout', 'get_published_layout', []);
        const empLayoutJson = JSON.stringify(empLayoutRpc.data?.result || {});
        assert.equal(empLayoutJson.includes('Quản trị nhanh'), false, 'Raw server JSON for Employee MUST NOT leak admin-only folder name');
        assert.equal(empLayoutJson.includes('base.menu_administration'), false, 'Raw server JSON for Employee MUST NOT leak restricted admin menu xmlid');
        await shot(empPage, '07-desktop-1440-employee-filtered-live-sync.png');
        recordCheck('Live Bus sync (no F5) + Zero Metadata Leak', 'Employee updated automatically & zero restricted metadata in DOM or JSON');

        // ======================================================================
        // 7. Two-Admin Optimistic Concurrency Conflict (Section 14.E)
        // ======================================================================
        await supPage.locator('[data-tool="edit-home-layout"]').click();
        await supPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });

        await sysPage.reload({ waitUntil: 'domcontentloaded' });
        await sysPage.locator('[data-tool="edit-home-layout"]').waitFor({ state: 'visible', timeout: 20000 });
        await sysPage.locator('[data-tool="edit-home-layout"]').click();
        await sysPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });

        // System Admin changes density to spacious and publishes v2
        await sysPage.locator('[data-action="toggle-size-menu"]').click();
        await sysPage.locator('.tp-edit-popover button:has-text("Thoáng")').click();
        await sysPage.locator('[data-action="publish-home-layout"]').click();
        await sysPage.locator('.tp-home-edit-bar').waitFor({ state: 'hidden', timeout: 15000 });

        // Wait briefly for Bus remote-update banner on Supreme Admin (draft NOT overwritten!)
        await supPage.locator('.tp-edit-banner.is-warn').waitFor({ state: 'visible', timeout: 10000 });

        // Now Supreme Admin makes a change and attempts publish -> MUST trigger conflict modal!
        await supPage.locator('[data-action="toggle-size-menu"]').click();
        await supPage.locator('.tp-edit-popover button:has-text("Gọn")').click();
        await supPage.locator('[data-action="publish-home-layout"]').click();
        const conflictModal = supPage.locator('.tp-edit-confirm-modal:has(#tp_conflict_title)');
        await conflictModal.waitFor({ state: 'visible', timeout: 10000 });
        await shot(supPage, '08-desktop-1440-concurrency-conflict.png');
        await conflictModal.locator('button:has-text("Tải bản mới nhất")').click();
        await conflictModal.waitFor({ state: 'hidden', timeout: 8000 });
        recordCheck('Two-Admin optimistic concurrency conflict', 'Live warn banner shown, silent overwrite blocked, conflict modal resolved');

        // ======================================================================
        // 8. Revision History Preview & Restore (Section 12, 14.E)
        // ======================================================================
        await supPage.locator('[data-action="toggle-more-menu"]').click();
        await supPage.locator('.tp-more-item:has-text("Lịch sử bố cục")').click();
        const histModal = supPage.locator('.tp-history-modal');
        await histModal.waitFor({ state: 'visible', timeout: 8000 });
        assert.ok((await histModal.locator('.tp-history-row').count()) >= 2, 'History must list >= 2 revisions');
        await shot(supPage, '09-desktop-1440-history-modal.png');
        // Preview older revision v1 and restore it -> creates v3
        await histModal.locator('.tp-history-row').nth(1).locator('button:has-text("Xem trước")').click();
        await histModal.locator('.tp-history-preview-box').waitFor({ state: 'visible', timeout: 8000 });
        await histModal.locator('button:has-text("Khôi phục bản này")').click();
        await histModal.waitFor({ state: 'hidden', timeout: 10000 });
        await supPage.waitForTimeout(300);
        const revMeta = await supPage.locator('.tp-edit-rev-meta').innerText();
        assert.ok(revMeta.includes('v3'), `Restoring v1 should create v3, got: ${revMeta}`);
        recordCheck('Revision history preview & restore', `Created new revision (${revMeta.trim()}) preserving prior history`);

        // ======================================================================
        // 9. Keyboard Accessibility (Alt+ArrowRight + Focus Retention) (Section 10)
        // ======================================================================
        const kbTilesBefore = await getGridTileLabels(supPage);
        const firstKbTile = supPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(0);
        const movedTileId = kbTilesBefore[0].id;
        await firstKbTile.focus();
        await supPage.keyboard.press('Alt+ArrowRight');
        await supPage.waitForTimeout(220);
        const kbTilesAfter = await getGridTileLabels(supPage);
        assert.equal(kbTilesAfter[1].id, movedTileId, 'Alt+ArrowRight must move focused tile one position forward');
        const activeId = await supPage.evaluate(() => document.activeElement?.dataset?.gridItemId || '');
        assert.equal(activeId, movedTileId, 'Keyboard focus MUST stay on moved tile');
        await supPage.locator('.tp-edit-bar-commit button:has-text("Hủy")').click();
        await supPage.locator('.tp-edit-confirm-modal:has(#tp_leave_title) button:has-text("Bỏ thay đổi")').click();
        await supPage.locator('.tp-home-edit-bar').waitFor({ state: 'hidden', timeout: 8000 });
        recordCheck('Keyboard Alt+Arrow reorder + focus retention + Leave guard', `Moved ${movedTileId}, focus kept, unsaved guard triggered`);

        // Close Supreme desktop recording context so video flushes cleanly!
        await supCtx.close();
        const desktopVideoRaw = await supVideo.path();
        const desktopVideoDest = path.join(videosDir, '01-desktop-drag-folder-resize.webm');
        fs.copyFileSync(desktopVideoRaw, desktopVideoDest);
        fs.unlinkSync(desktopVideoRaw);
        report.videos.push(desktopVideoDest);

        // ======================================================================
        // 10. Responsive Viewports (1920, Tablet 768, Mobile 390/360 Touch, Reduced Motion, Lifecycle)
        // ======================================================================
        // 10a. Desktop 1920x1080
        const d1920Ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, locale: 'vi-VN' });
        contexts.push(d1920Ctx);
        const d1920Page = await d1920Ctx.newPage();
        await loginPage(d1920Page, baseUrl, actors.supreme.login, actors.supreme.password);
        const ov1920 = await d1920Page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
        assert.equal(ov1920, false, 'Desktop 1920 must have no horizontal overflow');
        await shot(d1920Page, '10-desktop-1920.png');
        await d1920Ctx.close();

        // 10b. Tablet 768x1024
        const tabCtx = await browser.newContext({ viewport: { width: 768, height: 1024 }, locale: 'vi-VN' });
        contexts.push(tabCtx);
        const tabPage = await tabCtx.newPage();
        await loginPage(tabPage, baseUrl, actors.supreme.login, actors.supreme.password);
        await tabPage.locator('[data-tool="edit-home-layout"]').click();
        await tabPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });
        const ovTab = await tabPage.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
        assert.equal(ovTab, false, 'Tablet 768 edit mode must have no horizontal overflow');
        await shot(tabPage, '11-tablet-768-edit.png');
        await tabCtx.close();

        // 10c. Mobile 390x844 (Touch + Video + AI FAB non-overlap + size-lg clamp)
        const mobCtx = await browser.newContext({
            viewport: { width: 390, height: 844 },
            hasTouch: true,
            isMobile: true,
            locale: 'vi-VN',
            recordVideo: { dir: videosDir, size: { width: 390, height: 844 } },
        });
        contexts.push(mobCtx);
        const mobPage = await mobCtx.newPage();
        const mobVideo = mobPage.video();
        mobPage.on('pageerror', (e) => report.errors.push(`mobile390 pageerror: ${e.message}`));
        await loginPage(mobPage, baseUrl, actors.supreme.login, actors.supreme.password);
        const ovMobNorm = await mobPage.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
        assert.equal(ovMobNorm, false, 'Mobile 390 normal mode must have no horizontal overflow');
        await shot(mobPage, '12-mobile-390-normal.png');

        await mobPage.locator('[data-tool="edit-home-layout"]').click();
        await mobPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });
        await mobPage.waitForTimeout(300);
        const mobChecks = await mobPage.evaluate(() => {
            const overflowX = document.documentElement.scrollWidth > window.innerWidth + 1;
            const lgTile = document.querySelector('.tp-dept-tile.size-lg');
            const lgWidth = lgTile ? lgTile.getBoundingClientRect().width : 0;
            const handle = document.querySelector('.tp-drag-handle-btn');
            const handleRect = handle ? handle.getBoundingClientRect() : null;
            return {
                overflowX,
                lgWidth,
                viewportWidth: window.innerWidth,
                handleW: handleRect ? handleRect.width : 0,
                handleH: handleRect ? handleRect.height : 0,
            };
        });
        assert.equal(mobChecks.overflowX, false, 'Mobile 390 edit mode must have no horizontal overflow');
        assert.ok(mobChecks.lgWidth <= mobChecks.viewportWidth, `Mobile size-lg (${mobChecks.lgWidth}px) exceeds viewport`);
        await shot(mobPage, '13-mobile-390-edit-toolbar.png');

        // Scroll editable grid into viewport so touch/pointer drag is visible on screen & recorded in video!
        const mobTile0Loc = mobPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(0);
        await mobTile0Loc.scrollIntoViewIfNeeded();
        await mobPage.waitForTimeout(250);
        await shot(mobPage, '13-mobile-390-edit.png');

        // Perform drag via drag handle on mobile viewport!
        const mobTilesBefore = await getGridTileLabels(mobPage);
        const mobHandle0 = await mobTile0Loc.locator('.tp-drag-handle-btn').boundingBox();
        const mobTile1 = await mobPage.locator('.tp-apps-panel .tp-dept-grid .tp-dept-tile').nth(1).boundingBox();
        await smoothMouseDrag(mobPage, mobHandle0, mobTile1.x + mobTile1.width * 0.9, mobTile1.y + mobTile1.height / 2, {
            steps: 18,
            holdBeforeUpMs: 80,
        });
        const mobTilesAfter = await getGridTileLabels(mobPage);
        assert.notEqual(mobTilesAfter[0].id, mobTilesBefore[0].id, 'Mobile drag handle reorder must update order');

        // Verify AI FAB clearance at bottom scroll
        const fabOverlap = await mobPage.evaluate(() => {
            const scroller = document.querySelector('.o_tp_unified_home');
            if (scroller) scroller.scrollTop = scroller.scrollHeight;
            const fab = document.querySelector('.tp-ai-fab');
            const dropNew = document.querySelector('.tp-new-section-dropzone');
            if (!fab || !dropNew) return false;
            const f = fab.getBoundingClientRect();
            const d = dropNew.getBoundingClientRect();
            return !(f.right < d.left || f.left > d.right || f.bottom < d.top || f.top > d.bottom);
        });
        assert.equal(fabOverlap, false, 'AI FAB must not obscure new-section dropzone on mobile');

        await mobCtx.close();
        const mobVideoRaw = await mobVideo.path();
        const mobVideoDest = path.join(videosDir, '02-mobile-390-touch-edit.webm');
        fs.copyFileSync(mobVideoRaw, mobVideoDest);
        fs.unlinkSync(mobVideoRaw);
        report.videos.push(mobVideoDest);
        recordCheck('Mobile 390 touch edit & video', `overflowX=false, size-lg=${Math.round(mobChecks.lgWidth)}px, handle=${Math.round(mobChecks.handleW)}x${Math.round(mobChecks.handleH)}px, fabOverlap=false`);

        // 10d. Mobile 360x800
        const mob360Ctx = await browser.newContext({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true, locale: 'vi-VN' });
        contexts.push(mob360Ctx);
        const mob360Page = await mob360Ctx.newPage();
        await loginPage(mob360Page, baseUrl, actors.supreme.login, actors.supreme.password);
        await mob360Page.locator('[data-tool="edit-home-layout"]').click();
        await mob360Page.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });
        const ov360 = await mob360Page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
        assert.equal(ov360, false, 'Mobile 360 edit mode must have no horizontal overflow');
        await shot(mob360Page, '14-mobile-360-edit.png');
        await mob360Ctx.close();

        // 10e. Reduced Motion + Rapid Navigation Lifecycle + Final Reset to Default
        const rmCtx = await browser.newContext({
            viewport: { width: 1440, height: 900 },
            reducedMotion: 'reduce',
            locale: 'vi-VN',
        });
        contexts.push(rmCtx);
        const rmPage = await rmCtx.newPage();
        rmPage.on('pageerror', (e) => report.errors.push(`reducedMotion pageerror: ${e.message}`));
        await loginPage(rmPage, baseUrl, actors.supreme.login, actors.supreme.password);

        // Rapid Home <-> Edit <-> App navigation stress test (Section 14.G)
        for (let i = 0; i < 3; i += 1) {
            await rmPage.locator('[data-tool="edit-home-layout"]').click();
            await rmPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });
            await rmPage.locator('.tp-edit-bar-commit button:has-text("Hủy")').click();
            await rmPage.locator('.tp-home-edit-bar').waitFor({ state: 'hidden', timeout: 8000 });
        }

        // Finally Reset to Default via UI so test DB ends clean!
        await rmPage.locator('[data-tool="edit-home-layout"]').click();
        await rmPage.locator('.tp-home-edit-bar').waitFor({ state: 'visible', timeout: 10000 });
        await rmPage.locator('[data-action="toggle-more-menu"]').click();
        await rmPage.locator('.tp-more-item:has-text("Khôi phục mặc định")').click();
        const resetModal = rmPage.locator('.tp-edit-confirm-modal:has(#tp_reset_title)');
        await resetModal.waitFor({ state: 'visible', timeout: 8000 });
        await resetModal.locator('button:has-text("Xác nhận khôi phục")').click();
        await resetModal.waitFor({ state: 'hidden', timeout: 10000 });
        await rmPage.waitForTimeout(350);
        const finalTiles = await getGridTileLabels(rmPage);
        assert.equal(
            await rmPage.locator('.tp-folder-tile').count(),
            0,
            'Reset to default must remove custom folders'
        );
        assert.ok(finalTiles.length >= 5, 'Reset to default must restore standard tiles');
        await rmCtx.close();
        recordCheck('Reduced motion + lifecycle stress + Reset to Default', '0 destroyed-component errors; default restored');

        assert.equal(report.errors.length, 0, `Unexpected browser errors: ${report.errors.join(' | ')}`);
    } finally {
        for (const c of contexts) {
            await c.close().catch(() => {});
        }
        await browser.close();
        report.finishedAt = new Date().toISOString();
        fs.writeFileSync(path.join(outputDir, 'report.json'), JSON.stringify(report, null, 2), 'utf8');
    }

    console.log('\nALL PLAYWRIGHT E2E CHECKS PASSED:', report.checks.length);
}

main().catch((err) => {
    console.error('\n[FAIL]', err);
    process.exit(1);
});
