/** @odoo-module */
/**
 * ANN-UI-002 — small rich-text editor for announcements (no external library).
 * Toolbar: bold, italic, underline, bullet/numbered list, safe link, clear formatting.
 * Paste from Word/Docs is reduced to allowed tags; the server sanitizes again on save.
 */
import { Component, onMounted, onPatched, proxy, signal, t, useProps } from "@odoo/owl";

const BLOCK_TAGS = new Set(["P", "DIV", "H1", "H2", "H3", "H4", "H5", "H6", "BLOCKQUOTE", "PRE", "SECTION", "ARTICLE", "TR", "HEADER", "FOOTER"]);
const DROP_TAGS = new Set(["STYLE", "SCRIPT", "META", "LINK", "TITLE", "HEAD", "IMG", "SVG", "IFRAME", "OBJECT", "EMBED", "VIDEO", "AUDIO", "CANVAS", "FORM", "INPUT", "BUTTON", "SELECT", "TEXTAREA", "XML", "TEMPLATE", "NOSCRIPT"]);
const INLINE_MAP = { STRONG: "strong", B: "strong", EM: "em", I: "em", U: "u" };
const HAS_BLOCK_CHILD = "p,div,h1,h2,h3,h4,h5,h6,ul,ol,table,blockquote,pre,section,article";

function safeHref(href) {
    const v = String(href || "").trim();
    return /^(https?:\/\/|mailto:)/i.test(v) ? v : "";
}

function cleanInto(src, out, doc) {
    for (const node of Array.from(src.childNodes)) {
        if (node.nodeType === 3) {
            const text = node.nodeValue.replace(/[\r\n\t]+/g, " ");
            if (text) {
                out.appendChild(doc.createTextNode(text));
            }
            continue;
        }
        if (node.nodeType !== 1) {
            continue; // comments, Word conditional blocks
        }
        const tag = node.tagName.toUpperCase();
        if (DROP_TAGS.has(tag)) {
            continue;
        }
        if (tag === "BR") {
            out.appendChild(doc.createElement("br"));
            continue;
        }
        if (tag === "UL" || tag === "OL" || tag === "LI") {
            const el = doc.createElement(tag.toLowerCase());
            cleanInto(node, el, doc);
            out.appendChild(el);
            continue;
        }
        if (tag === "A") {
            const href = safeHref(node.getAttribute("href"));
            if (href) {
                const a = doc.createElement("a");
                a.setAttribute("href", href);
                a.setAttribute("target", "_blank");
                a.setAttribute("rel", "noopener noreferrer");
                cleanInto(node, a, doc);
                out.appendChild(a);
            } else {
                cleanInto(node, out, doc);
            }
            continue;
        }
        if (INLINE_MAP[tag]) {
            const el = doc.createElement(INLINE_MAP[tag]);
            cleanInto(node, el, doc);
            out.appendChild(el);
            continue;
        }
        if (tag === "TD" || tag === "TH") {
            cleanInto(node, out, doc);
            out.appendChild(doc.createTextNode(" | "));
            continue;
        }
        if (BLOCK_TAGS.has(tag)) {
            if (node.querySelector(HAS_BLOCK_CHILD)) {
                cleanInto(node, out, doc);
            } else {
                const p = doc.createElement("p");
                cleanInto(node, p, doc);
                if (p.textContent.trim() || p.querySelector("br")) {
                    out.appendChild(p);
                }
            }
            continue;
        }
        // span/font/o:p/table wrappers…: keep text, honour bold/italic from inline style (Google Docs).
        const style = (node.getAttribute("style") || "").toLowerCase();
        let target = out;
        if (/font-weight:\s*(bold|[6-9]00)/.test(style)) {
            const s = doc.createElement("strong");
            target.appendChild(s);
            target = s;
        }
        if (/font-style:\s*italic/.test(style)) {
            const e = doc.createElement("em");
            target.appendChild(e);
            target = e;
        }
        cleanInto(node, target, doc);
    }
}

export function cleanPastedHtml(html) {
    const parsed = new DOMParser().parseFromString(String(html || ""), "text/html");
    const box = document.createElement("div");
    cleanInto(parsed.body, box, document);
    return box.innerHTML.replace(/( \| )+(<\/p>|$)/g, "$2");
}

export class TpAnnRichEditor extends Component {
    static template = "tp_digital_office.AnnRichEditor";
    props = useProps({
        editorId: t.string(),
        html: t.string().optional(""),
        sessionKey: t.any().optional(""),
        placeholder: t.string().optional(""),
        invalid: t.boolean().optional(false),
        describedBy: t.string().optional(""),
        labelledBy: t.string().optional(""),
        onChange: t.function(),
    });

    setup() {
        this.editorRef = signal.ref();
        this.linkInputRef = signal.ref();
        this.ui = proxy({ linkOpen: false, linkUrl: "", linkError: "" });
        this._appliedKey = null;
        this._savedRange = null;
        onMounted(() => this._applyInitial());
        onPatched(() => this._applyInitial());
    }

    _applyInitial() {
        const ed = this.editorRef();
        if (!ed) {
            return;
        }
        const key = String(this.props.sessionKey ?? "");
        if (this._appliedKey !== key) {
            this._appliedKey = key;
            ed.innerHTML = this.props.html || "";
        }
    }

    emit() {
        const ed = this.editorRef();
        if (!ed) {
            return;
        }
        const text = (ed.innerText || "").replace(/ /g, " ").trim();
        this.props.onChange(text ? ed.innerHTML : "", text);
    }

    exec(cmd) {
        const ed = this.editorRef();
        if (!ed) {
            return;
        }
        ed.focus();
        try {
            document.execCommand(cmd, false, null);
        } catch {
            // older browsers: ignore unsupported command
        }
        this.emit();
    }

    onPaste(ev) {
        const data = ev.clipboardData;
        if (!data) {
            return;
        }
        ev.preventDefault();
        const html = data.getData("text/html");
        if (html) {
            document.execCommand("insertHTML", false, cleanPastedHtml(html));
        } else {
            document.execCommand("insertText", false, data.getData("text/plain") || "");
        }
        this.emit();
    }

    onDrop(ev) {
        // Files dropped on the text area belong to the attachment box, not inline content.
        if (ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes("Files")) {
            ev.preventDefault();
        }
    }

    openLink() {
        const sel = window.getSelection();
        const ed = this.editorRef();
        this._savedRange = null;
        if (sel && sel.rangeCount && ed && ed.contains(sel.anchorNode)) {
            this._savedRange = sel.getRangeAt(0).cloneRange();
        }
        this.ui.linkOpen = true;
        this.ui.linkUrl = "https://";
        this.ui.linkError = "";
        setTimeout(() => {
            const input = this.linkInputRef();
            if (input) {
                input.focus();
                input.select();
            }
        }, 0);
    }

    closeLink() {
        this.ui.linkOpen = false;
        this.ui.linkError = "";
        const ed = this.editorRef();
        if (ed) {
            ed.focus();
        }
    }

    onLinkKey(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.insertLink();
        } else if (ev.key === "Escape") {
            ev.preventDefault();
            this.closeLink();
        }
    }

    insertLink() {
        const href = safeHref(this.ui.linkUrl);
        if (!href || href === "https://") {
            this.ui.linkError = "Đường dẫn phải bắt đầu bằng https:// hoặc http://";
            return;
        }
        const ed = this.editorRef();
        ed.focus();
        const sel = window.getSelection();
        if (this._savedRange) {
            sel.removeAllRanges();
            sel.addRange(this._savedRange);
        }
        const a = document.createElement("a");
        a.setAttribute("href", href);
        a.setAttribute("target", "_blank");
        a.setAttribute("rel", "noopener noreferrer");
        if (sel.rangeCount && !sel.getRangeAt(0).collapsed && ed.contains(sel.anchorNode)) {
            a.textContent = sel.toString();
        } else {
            a.textContent = href;
        }
        document.execCommand("insertHTML", false, a.outerHTML);
        this.ui.linkOpen = false;
        this.emit();
    }
}
