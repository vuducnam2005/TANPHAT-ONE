/** @odoo-module */
/** Safe structured Markdown parser (AST nodes rendered via OWL t-out; never HTML injection / t-raw). */

function parseInlineSpans(line) {
    const spans = [];
    const pattern = /(\*\*[^*]+\*\*|_[^_]+_|`[^`]+`)/g;
    let lastIndex = 0;
    let match;
    while ((match = pattern.exec(line)) !== null) {
        if (match.index > lastIndex) {
            spans.push({ kind: "text", text: line.slice(lastIndex, match.index) });
        }
        const token = match[0];
        if (token.startsWith("**") && token.endsWith("**")) {
            spans.push({ kind: "bold", text: token.slice(2, -2) });
        } else if (token.startsWith("_") && token.endsWith("_")) {
            spans.push({ kind: "italic", text: token.slice(1, -1) });
        } else if (token.startsWith("`") && token.endsWith("`")) {
            spans.push({ kind: "code", text: token.slice(1, -1) });
        }
        lastIndex = pattern.lastIndex;
    }
    if (lastIndex < line.length) {
        spans.push({ kind: "text", text: line.slice(lastIndex) });
    }
    return spans.length ? spans : [{ kind: "text", text: "" }];
}

export function parseSafeMarkdownBlocks(rawText) {
    const text = String(rawText || "").replace(/\r\n/g, "\n").trim();
    if (!text) {
        return [];
    }
    const lines = text.split("\n");
    const blocks = [];
    let listItems = null;

    const flushList = () => {
        if (listItems && listItems.length) {
            blocks.push({ kind: "list", items: listItems });
        }
        listItems = null;
    };

    for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trimEnd();
        const trimmed = line.trim();
        if (!trimmed) {
            flushList();
            continue;
        }
        if (/^#{1,4}\s+/.test(trimmed)) {
            flushList();
            blocks.push({
                kind: "heading",
                spans: parseInlineSpans(trimmed.replace(/^#{1,4}\s+/, "")),
            });
            continue;
        }
        const bulletMatch = trimmed.match(/^(?:[-*•]|\d+\.)\s+(.*)$/);
        if (bulletMatch) {
            if (!listItems) {
                listItems = [];
            }
            const indent = /^\s{2,}[-*•]/.test(line);
            listItems.push({ indent, spans: parseInlineSpans(bulletMatch[1]) });
            continue;
        }
        flushList();
        blocks.push({ kind: "paragraph", spans: parseInlineSpans(trimmed) });
    }
    flushList();
    return blocks;
}
