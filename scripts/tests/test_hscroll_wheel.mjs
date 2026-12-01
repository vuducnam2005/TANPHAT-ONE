// HR-SCROLL-001 — mouse wheel scrolls one-row tab strips sideways.
// Run: node --test scripts/tests/test_hscroll_wheel.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const raw = readFileSync(
    resolve(here, "../../custom_addons/tp_web_home/static/src/views/hscroll_wheel.js"),
    "utf8"
);
// The Odoo imports are only used by the service start(); stub them to test the pure rules.
const source = raw
    .replace(/^import .*$/gm, "")
    .replace(/^registry\.category.*$/m, "")
    .concat("\nconst browser = {}; const registry = null;\n");
const mod = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

const strip = (scrollLeft = 0, scrollWidth = 1300, clientWidth = 1000) => ({ scrollLeft, scrollWidth, clientWidth });
const wheel = (deltaY, extra = {}) => ({ deltaY, deltaX: 0, deltaMode: 0, ...extra });

test("vertical wheel moves the strip sideways within its range", () => {
    assert.equal(mod.nextScrollLeft(strip(0), wheel(120)), 120);
    assert.equal(mod.nextScrollLeft(strip(250), wheel(120)), 300); // clamped to max = 300
    assert.equal(mod.nextScrollLeft(strip(100), wheel(-500)), 0);
});

test("at the end of the strip the page keeps the wheel", () => {
    assert.equal(mod.nextScrollLeft(strip(300), wheel(120)), null);
    assert.equal(mod.nextScrollLeft(strip(0), wheel(-120)), null);
});

test("modifier keys and horizontal gestures keep their native behaviour", () => {
    for (const key of ["ctrlKey", "shiftKey", "altKey", "metaKey"]) {
        assert.equal(mod.nextScrollLeft(strip(0), wheel(120, { [key]: true })), null);
    }
    assert.equal(mod.nextScrollLeft(strip(0), wheel(20, { deltaX: 40 })), null);
});

test("line and page delta modes are converted to pixels", () => {
    assert.equal(mod.wheelPixels(wheel(3, { deltaMode: 1 }), 1000), 48);
    assert.equal(mod.wheelPixels(wheel(1, { deltaMode: 2 }), 1000), 1000);
    assert.equal(mod.wheelPixels(wheel(57), 1000), 57);
});

test("only real tab strips are matched (wide lists keep vertical page scrolling)", () => {
    assert.match(mod.HSCROLL_STRIPS, /\.o_notebook \.nav-tabs/);
    assert.doesNotMatch(mod.HSCROLL_STRIPS, /o_list_renderer|table/);
});
