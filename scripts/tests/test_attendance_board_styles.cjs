// Read-only layout regression on the existing local test DB; credentials stay in a private file.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.TP_PLAYWRIGHT_MODULE || '../../frontend/node_modules/playwright');

const base = 'http://localhost:18079';
const output = path.resolve(process.env.TP_ATT_BOARD_OUTPUT || '.local/att-board-css-001/after');
assert(process.env.TP_ATT_BOARD_LOGIN_FILE, 'Provide a private local-test login JSON');
const login = JSON.parse(fs.readFileSync(process.env.TP_ATT_BOARD_LOGIN_FILE, 'utf8'));
assert.equal(login.db, 'tp_tanphat_test', 'Only the existing local test database is allowed');

async function run() {
    fs.mkdirSync(output, { recursive: true });
    const browser = await chromium.launch({
        headless: true,
        ...(fs.existsSync(chromium.executablePath()) ? {} : { channel: 'msedge' }),
    });
    const context = await browser.newContext({ locale: 'vi-VN' });
    const page = await context.newPage();
    page.setDefaultTimeout(60000);
    const errors = [], results = [];
    page.on('pageerror', e => errors.push(e.message));
    try {
        await page.goto(`${base}/web/login?db=tp_tanphat_test`, { waitUntil: 'domcontentloaded' });
        await page.locator('input[name="login"]').waitFor();
        try {
            await page.locator('input[name="login"]').fill(login.login);
            await page.locator('input[name="password"]').fill(login.password);
        } catch {
            throw new Error('Private test login form was unavailable');
        }
        await Promise.all([
            page.waitForURL(url => !/web\/login|dang-nhap/.test(url.pathname)),
            page.locator('button[type="submit"]').click(),
        ]);
        for (const width of [1440, 1920, 768, 390]) {
            await page.setViewportSize({ width, height: 900 });
            await page.goto(`${base}/app/cham-cong/bang-cong`, { waitUntil: 'domcontentloaded' });
            await page.locator('.o_tp_att_board[aria-busy="false"]').waitFor();
            await page.waitForFunction(() => getComputedStyle(document.querySelector('.o_tp_att_board')).opacity === '1');
            if (width < 768) {
                await page.screenshot({ path: path.join(output, `${width}-cards.png`) });
                await page.getByRole('button', { name: 'Bảng ngang', exact: true }).click();
            }
            for (const mode of ['Ngày', 'Tuần', 'Tháng']) {
                const toolbar = page.locator('.o_tp_att_toolbar');
                if (!await toolbar.isVisible()) await page.locator('.o_tp_att_mobile_bar > button').click();
                const button = toolbar.getByRole('button', { name: mode, exact: true });
                if (!(await button.getAttribute('class') || '').includes('active')) {
                    await Promise.all([
                        page.waitForResponse(r => r.url().includes('/tp_sheet') && r.status() === 200),
                        button.click(),
                    ]);
                }
                await page.locator('.o_tp_att_board[aria-busy="false"]').waitFor();
                const metrics = await page.evaluate(() => {
                    const wrap = document.querySelector('.o_tp_att_sheet_wrap');
                    const table = wrap.querySelector('table');
                    const header = table.querySelector('thead th.o_col_day');
                    const pair = table.querySelector('.o_person_pair');
                    const code = pair?.querySelector('.o_col_code');
                    const name = pair?.querySelector('.o_col_name');
                    const button = pair?.querySelector('.o_person_name_btn');
                    return {
                        rows: table.querySelectorAll('.o_person_pair').length,
                        overflow: getComputedStyle(wrap).overflowX,
                        collapse: getComputedStyle(table).borderCollapse,
                        border: getComputedStyle(header).borderRightWidth,
                        headerPosition: getComputedStyle(header).position,
                        nameBorder: button && getComputedStyle(button).borderTopWidth,
                        namePosition: name && getComputedStyle(name).position,
                        stickyOverlap: name && code ? code.getBoundingClientRect().right - name.getBoundingClientRect().left : 0,
                        documentOverflow: document.documentElement.scrollWidth - innerWidth,
                        scrollWidth: wrap.scrollWidth, wrapWidth: wrap.clientWidth,
                    };
                });
                results.push({ width, mode, ...metrics });
                await page.screenshot({ path: path.join(output, `${width}-${mode}.png`) });
                assert(metrics.rows > 0, 'Existing test roster must be visible');
                assert(['auto', 'scroll'].includes(metrics.overflow), 'ATTENDANCE_TABLE_STYLE_MISSING: internal scrollport');
                assert.equal(metrics.collapse, 'separate', 'Attendance table geometry missing');
                assert(parseFloat(metrics.border) > 0, 'Attendance grid borders missing');
                assert.equal(metrics.nameBorder, '0px', 'Default browser button border leaked into employee name');
                assert.equal(metrics.headerPosition, 'sticky', 'Table headings must stay visible');
                assert.equal(metrics.namePosition, width < 768 ? 'static' : 'sticky');
                assert(metrics.documentOverflow <= 1, 'Table overflow escaped to the document');
                if (width >= 768) assert(metrics.stickyOverlap <= 1, 'Frozen code/name columns overlap');
                if (metrics.scrollWidth > metrics.wrapWidth + 2) {
                    const wrap = page.locator('.o_tp_att_sheet_wrap');
                    await wrap.hover();
                    await page.mouse.wheel(600, 0);
                    await page.waitForFunction(() => document.querySelector('.o_tp_att_sheet_wrap').scrollLeft > 0);
                    await page.mouse.wheel(-5000, 0);
                    await page.waitForFunction(() => document.querySelector('.o_tp_att_sheet_wrap').scrollLeft <= 1);
                }
            }
        }
        assert.deepEqual(errors, [], 'Browser JavaScript errors');
    } finally {
        fs.writeFileSync(path.join(output, 'results.json'), JSON.stringify({ results, errors }, null, 2));
        await browser.close();
    }
    console.log(`ATTENDANCE_BOARD_STYLES_OK: ${results.length} viewport/mode cases`);
}

run().catch(e => { console.error(e.message); process.exitCode = 1; });
