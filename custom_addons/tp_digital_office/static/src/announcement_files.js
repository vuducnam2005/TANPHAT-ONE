/** @odoo-module */
/**
 * ANN-UI-002 — announcement attachments: one upload queue (real XHR progress, 2 parallel,
 * idempotent upload keys), the compose drop zone and the reader's attachment grid.
 * Limits come from the backend (`announcement_files.public_limits`); the server re-checks all.
 */
import { Component, proxy, signal, t, useProps } from "@odoo/owl";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { uuid } from "@web/core/utils/strings";
import { saveError } from "@tp_web_home/validation/validation";

export const UPLOAD_URL = "/tp_digital_office/upload_attachment";
const MAX_PARALLEL = 2;
const MB = 1024 * 1024;

export const DEFAULT_LIMITS = {
    max_file_bytes: 20 * MB,
    max_files: 20,
    max_total_bytes: 100 * MB,
    blocked_extensions: [
        ".html", ".htm", ".xhtml", ".svg", ".svgz", ".xml", ".xsl", ".hta", ".js", ".mjs", ".vbs",
        ".exe", ".dll", ".com", ".bat", ".cmd", ".ps1", ".sh", ".lnk", ".reg", ".msi", ".scr", ".jar", ".php",
    ],
    accept_hint: "PDF, Word, Excel, PowerPoint, ảnh PNG/JPG/WebP và tệp văn phòng thông dụng khác",
};

/** Codes where sending the same bytes again cannot succeed. */
const NON_RETRYABLE = new Set(["empty", "too_large", "blocked", "mismatch"]);
const LOCAL_PREVIEW = { "application/pdf": "pdf", "image/png": "image", "image/jpeg": "image", "image/webp": "image", "image/gif": "image" };

export const KIND_LABELS = {
    pdf: "PDF",
    image: "Ảnh",
    word: "Word",
    excel: "Excel",
    powerpoint: "PowerPoint",
    archive: "Tệp nén",
    text: "Văn bản",
    other: "Tệp",
};
export const KIND_BADGES = {
    pdf: "PDF",
    image: "ẢNH",
    word: "DOC",
    excel: "XLS",
    powerpoint: "PPT",
    archive: "ZIP",
    text: "TXT",
    other: "TỆP",
};
export const STATUS_LABELS = {
    queued: "Chờ tải",
    uploading: "Đang tải",
    done: "Đã tải lên",
    failed: "Tải thất bại",
    canceled: "Đã hủy",
};

export function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (n <= 0) {
        return "0 KB";
    }
    if (n < 1024) {
        return `${n} B`;
    }
    if (n < MB) {
        return `${Math.max(1, Math.round(n / 1024))} KB`;
    }
    const v = n / MB;
    return `${(v >= 10 ? v.toFixed(0) : v.toFixed(1)).replace(".", ",")} MB`;
}

export function splitFileName(name) {
    const s = String(name || "");
    const dot = s.lastIndexOf(".");
    if (dot <= 0 || s.length - dot > 12) {
        return { stem: s, ext: "" };
    }
    return { stem: s.slice(0, dot), ext: s.slice(dot) };
}

export function fileKind(name, mimetype) {
    const mime = String(mimetype || "").toLowerCase();
    const ext = splitFileName(name).ext.toLowerCase();
    if (mime === "application/pdf" || ext === ".pdf") {
        return "pdf";
    }
    if (mime.startsWith("image/") || [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic"].includes(ext)) {
        return "image";
    }
    if (mime.includes("wordprocessing") || mime === "application/msword" || [".doc", ".docx", ".odt", ".rtf"].includes(ext)) {
        return "word";
    }
    if (mime.includes("spreadsheet") || mime === "application/vnd.ms-excel" || [".xls", ".xlsx", ".ods", ".csv"].includes(ext)) {
        return "excel";
    }
    if (mime.includes("presentation") || mime === "application/vnd.ms-powerpoint" || [".ppt", ".pptx", ".odp"].includes(ext)) {
        return "powerpoint";
    }
    if ([".zip", ".rar", ".7z"].includes(ext) || /zip|rar|7z/.test(mime)) {
        return "archive";
    }
    if (mime.startsWith("text/") || ext === ".txt") {
        return "text";
    }
    return "other";
}

export function downloadHref(url) {
    if (!url) {
        return "";
    }
    return `${url}${url.includes("?") ? "&" : "?"}download=1`;
}

/** File object for Odoo's FileViewer (internal PDF.js viewer / image lightbox only). */
export function viewerFile(att, localUrl = "") {
    const preview = att.preview || "";
    const src = localUrl || att.download_url || "";
    const isPdf = preview === "pdf";
    const isImage = preview === "image";
    return {
        id: att.id || att.key,
        name: att.name,
        mimetype: att.mimetype,
        isPdf,
        isImage,
        isViewable: Boolean(src) && (isPdf || isImage),
        defaultSource: isPdf ? `/web/static/lib/pdfjs/web/viewer.html?file=${encodeURIComponent(src)}#pagemode=none` : src,
        downloadUrl: localUrl ? src : downloadHref(att.download_url),
    };
}

/**
 * Browser-side queue for one target (a draft announcement or a pending revision).
 * Reactive rows live in ``state.items``; File/XHR objects stay outside the proxy.
 */
export class AnnUploadQueue {
    constructor({ orm, stage = false, limits = null }) {
        this.orm = orm;
        this.stage = stage;
        this.limits = { ...DEFAULT_LIMITS, ...(limits || {}) };
        this.target = null;
        this.state = proxy({ items: [], targetId: 0 });
        this._raw = new Map();
        this._waiters = [];
    }

    get resModel() {
        return this.stage ? "tp.announcement.version" : "tp.announcement";
    }

    reset({ limits = null, attachments = [], targetId = 0 } = {}) {
        this.abortAll();
        for (const raw of this._raw.values()) {
            if (raw.localUrl) {
                URL.revokeObjectURL(raw.localUrl);
            }
        }
        this._raw.clear();
        if (limits) {
            this.limits = { ...DEFAULT_LIMITS, ...limits };
        }
        this.state.items.splice(0, this.state.items.length);
        for (const att of attachments || []) {
            this.state.items.push(this._rowFromAttachment(att));
        }
        this.target = targetId ? { resId: targetId } : null;
        this.state.targetId = targetId || 0;
        this._release();
    }

    setTarget(resId) {
        this.target = resId ? { resId } : null;
        this.state.targetId = resId || 0;
        this._pump();
    }

    _rowFromAttachment(att) {
        return {
            key: att.upload_key || `srv-${att.id}`,
            name: att.name,
            size: att.file_size || 0,
            kind: att.kind || fileKind(att.name, att.mimetype),
            mimetype: att.mimetype || "",
            status: "done",
            progress: 100,
            serverCheck: false,
            error: "",
            code: "",
            warning: "",
            attachment: att,
            thumb: "",
            expanded: false,
            uncertain: false,
            busy: false,
        };
    }

    _get(key) {
        return this.state.items.find((i) => i.key === key);
    }

    _active() {
        return this.state.items.filter((i) => ["queued", "uploading", "done"].includes(i.status));
    }

    counts() {
        const c = { queued: 0, uploading: 0, done: 0, failed: 0, canceled: 0, total: this.state.items.length };
        for (const i of this.state.items) {
            c[i.status] += 1;
        }
        return c;
    }

    activeBytes() {
        return this._active().reduce((sum, i) => sum + (i.size || 0), 0);
    }

    doneIds() {
        return this.state.items.filter((i) => i.status === "done" && i.attachment).map((i) => i.attachment.id);
    }

    doneAttachments() {
        return this.state.items.filter((i) => i.status === "done" && i.attachment).map((i) => i.attachment);
    }

    /** Files that exist only in this browser tab (or failed): leaving loses them. */
    hasUnsaved() {
        return this.state.items.some((i) => ["queued", "uploading", "failed"].includes(i.status));
    }

    isBusy() {
        return this.state.items.some((i) => i.status === "uploading" || i.busy);
    }

    _precheck(file) {
        const L = this.limits;
        const ext = splitFileName(file.name).ext.toLowerCase();
        if (!file.size) {
            return { code: "empty", message: "Tệp rỗng (0 byte) hoặc không đọc được dữ liệu." };
        }
        if (file.size > L.max_file_bytes) {
            return { code: "too_large", message: `Tệp ${formatBytes(file.size)} vượt giới hạn ${formatBytes(L.max_file_bytes)} mỗi tệp.` };
        }
        if (ext && (L.blocked_extensions || []).includes(ext)) {
            return { code: "blocked", message: `Không cho phép tệp ${ext} vì lý do an toàn (HTML, SVG, XML, script hoặc tệp thực thi).` };
        }
        const active = this._active();
        if (active.length + 1 > L.max_files) {
            return { code: "too_many", message: `Mỗi thông báo tối đa ${L.max_files} tệp. Bỏ bớt tệp rồi bấm Thử lại.` };
        }
        if (this.activeBytes() + file.size > L.max_total_bytes) {
            return { code: "total_too_large", message: `Tổng dung lượng vượt ${formatBytes(L.max_total_bytes)} mỗi thông báo. Bỏ bớt tệp rồi bấm Thử lại.` };
        }
        return null;
    }

    addFiles(fileList) {
        const added = [];
        for (const file of Array.from(fileList || [])) {
            const key = uuid();
            const kind = fileKind(file.name, file.type);
            const row = {
                key,
                name: file.name || "tep-dinh-kem",
                size: file.size || 0,
                kind,
                mimetype: file.type || "",
                status: "queued",
                progress: null,
                serverCheck: false,
                error: "",
                code: "",
                warning: "",
                attachment: null,
                thumb: "",
                expanded: false,
                uncertain: false,
                busy: false,
            };
            const err = this._precheck(file);
            if (err) {
                row.status = "failed";
                row.code = err.code;
                row.error = err.message;
            } else {
                const twin = this.state.items.find(
                    (o) => o.status !== "canceled" && o.status !== "failed" && o.name === row.name && o.size === row.size
                );
                if (twin) {
                    row.warning = "Trùng tên và dung lượng với một tệp đã có trong danh sách. Bỏ một tệp nếu không cần đính kèm hai lần.";
                }
            }
            const raw = { file, xhr: null, localUrl: "" };
            if (LOCAL_PREVIEW[file.type] === "image" && !err) {
                raw.localUrl = URL.createObjectURL(file);
                row.thumb = raw.localUrl;
            }
            this._raw.set(key, raw);
            this.state.items.push(row);
            added.push(this._get(key));
        }
        this._pump();
        return added;
    }

    _pump() {
        if (!this.target) {
            this._release();
            return;
        }
        let inflight = this.state.items.filter((i) => i.status === "uploading").length;
        for (const item of this.state.items) {
            if (inflight >= MAX_PARALLEL) {
                break;
            }
            if (item.status === "queued") {
                inflight += 1;
                this._upload(item);
            }
        }
        this._release();
    }

    _upload(item) {
        const raw = this._raw.get(item.key);
        if (!raw || !raw.file) {
            this._fail(item, "lost", "Không còn dữ liệu tệp trong trình duyệt. Hãy chọn lại tệp.");
            return;
        }
        item.status = "uploading";
        item.progress = null;
        item.serverCheck = false;
        item.error = "";
        item.code = "";
        const fd = new FormData();
        fd.append("file", raw.file, raw.file.name);
        fd.append("res_model", this.resModel);
        fd.append("res_id", String(this.target.resId));
        fd.append("upload_key", item.key);
        fd.append("csrf_token", odoo.csrf_token);
        const xhr = new XMLHttpRequest();
        raw.xhr = xhr;
        xhr.open("POST", UPLOAD_URL);
        xhr.upload.onprogress = (ev) => {
            if (ev.lengthComputable && ev.total > 0) {
                const pct = Math.floor((ev.loaded * 100) / ev.total);
                item.progress = Math.min(100, pct);
                item.serverCheck = ev.loaded >= ev.total;
            }
        };
        xhr.onload = () => {
            raw.xhr = null;
            let data = null;
            try {
                data = JSON.parse(xhr.responseText || "null");
            } catch {
                data = null;
            }
            if (xhr.status >= 200 && xhr.status < 300 && data && data.ok) {
                this._done(item, data.attachment);
            } else if (data && data.code) {
                this._fail(item, data.code, data.error || "Máy chủ từ chối tệp.");
            } else if (xhr.status === 413) {
                this._fail(item, "too_large", `Tệp vượt giới hạn ${formatBytes(this.limits.max_file_bytes)} mỗi tệp.`);
            } else {
                // No JSON verdict (expired session, proxy error…): the server may still have stored it.
                item.uncertain = true;
                this._fail(item, "server", "Máy chủ chưa xác nhận đã nhận tệp (có thể phiên đăng nhập hết hạn hoặc lỗi mạng). Bấm Thử lại; hệ thống sẽ kiểm tra trước để không tải trùng.");
            }
            this._pump();
        };
        xhr.onerror = () => {
            raw.xhr = null;
            item.uncertain = true;
            this._fail(item, "network", "Mất kết nối khi tải tệp. Kiểm tra mạng rồi bấm Thử lại.");
            this._pump();
        };
        xhr.onabort = () => {
            raw.xhr = null;
            if (item.status === "uploading") {
                item.status = "canceled";
                item.progress = null;
                item.serverCheck = false;
                item.uncertain = true;
            }
            this._pump();
        };
        xhr.send(fd);
    }

    _done(item, att) {
        item.status = "done";
        item.progress = 100;
        item.serverCheck = false;
        item.error = "";
        item.code = "";
        item.uncertain = false;
        item.attachment = att;
        item.name = att.name || item.name;
        item.size = att.file_size || item.size;
        item.kind = att.kind || item.kind;
        item.mimetype = att.mimetype || item.mimetype;
        if (att.same_content_as && att.same_content_as !== att.name) {
            item.warning = `Nội dung giống hệt tệp "${att.same_content_as}" đã đính kèm. Bỏ một tệp nếu không cần.`;
        }
    }

    _fail(item, code, message) {
        item.status = "failed";
        item.progress = null;
        item.serverCheck = false;
        item.code = code;
        item.error = message;
    }

    canRetry(item) {
        return ["failed", "canceled"].includes(item.status) && !NON_RETRYABLE.has(item.code) && this._raw.get(item.key)?.file;
    }

    async _serverCopy(item) {
        if (!this.target) {
            return null;
        }
        const res = await this.orm.call("tp.announcement", "tp_announcement_upload_status", [
            this.target.resId,
            [item.key],
            this.stage,
        ]);
        return (res && res.items && res.items[item.key]) || null;
    }

    async retry(key) {
        const item = this._get(key);
        if (!item || !this.canRetry(item) || item.busy) {
            return;
        }
        const raw = this._raw.get(key);
        if (["too_many", "total_too_large"].includes(item.code)) {
            // A failed row is not counted, so this re-checks capacity after other files were removed.
            const err = this._precheck(raw.file);
            if (err) {
                this._fail(item, err.code, err.message);
                return;
            }
        }
        if (item.uncertain && this.target) {
            item.busy = true;
            try {
                const att = await this._serverCopy(item);
                if (att) {
                    this._done(item, att);
                    return;
                }
            } catch {
                // Status check failed: fall back to a normal upload with the same key (server is idempotent).
            } finally {
                item.busy = false;
                this._release();
            }
        }
        item.status = "queued";
        item.error = "";
        item.code = "";
        item.uncertain = false;
        this._pump();
    }

    cancel(key) {
        const item = this._get(key);
        if (!item) {
            return;
        }
        const raw = this._raw.get(key);
        if (item.status === "uploading" && raw && raw.xhr) {
            raw.xhr.abort();
        } else if (item.status === "queued") {
            item.status = "canceled";
            item.progress = null;
        }
        this._release();
    }

    async _deleteOnServer(attId) {
        const method = this.stage ? "tp_discard_staged_upload" : "tp_remove_draft_attachment";
        await this.orm.call("tp.announcement", method, [this.target.resId, attId]);
    }

    /** Remove a row; a stored file is deleted on the server first (the row stays if that fails). */
    async remove(key) {
        const item = this._get(key);
        if (!item || item.busy) {
            return;
        }
        if (item.status === "uploading") {
            this.cancel(key);
        }
        item.busy = true;
        try {
            let att = item.status === "done" ? item.attachment : null;
            if (!att && item.uncertain && this.target) {
                att = await this._serverCopy(item);
            }
            if (att && this.target) {
                await this._deleteOnServer(att.id);
            }
        } catch (err) {
            item.busy = false;
            item.error = saveError(err, { verb: "gỡ tệp" }).message;
            return;
        }
        const raw = this._raw.get(key);
        if (raw && raw.localUrl) {
            URL.revokeObjectURL(raw.localUrl);
        }
        this._raw.delete(key);
        const idx = this.state.items.findIndex((i) => i.key === key);
        if (idx >= 0) {
            this.state.items.splice(idx, 1);
        }
        this._release();
    }

    localPreviewUrl(key) {
        const raw = this._raw.get(key);
        if (!raw || !raw.file || !LOCAL_PREVIEW[raw.file.type]) {
            return "";
        }
        if (!raw.localUrl) {
            raw.localUrl = URL.createObjectURL(raw.file);
        }
        return raw.localUrl;
    }

    previewKind(item) {
        if (item.attachment && item.attachment.preview) {
            return item.attachment.preview;
        }
        const raw = this._raw.get(item.key);
        return (raw && raw.file && LOCAL_PREVIEW[raw.file.type]) || "";
    }

    abortAll() {
        for (const raw of this._raw.values()) {
            if (raw.xhr) {
                raw.xhr.abort();
            }
        }
    }

    /** Resolves once nothing is uploading/queued for the current target. */
    whenIdle() {
        if (!this._pending()) {
            return Promise.resolve();
        }
        return new Promise((resolve) => this._waiters.push(resolve));
    }

    _pending() {
        return this.state.items.some((i) => i.status === "uploading" || i.busy || (i.status === "queued" && this.target));
    }

    _release() {
        if (this._waiters.length && !this._pending()) {
            const waiters = this._waiters;
            this._waiters = [];
            for (const resolve of waiters) {
                resolve();
            }
        }
    }
}

export class TpAnnFileBox extends Component {
    static template = "tp_digital_office.AnnFileBox";
    props = useProps({
        queue: t.any(),
        boxId: t.string().optional("tp_ann_files"),
        title: t.string().optional("Tài liệu đính kèm"),
        disabled: t.boolean().optional(false),
        waitingHint: t.string().optional(""),
        onFilesAdded: t.function().optional(),
    });

    setup() {
        this.inputRef = signal.ref();
        this.ui = proxy({ dragOver: false });
        this.fileViewer = useFileViewer();
        this._dragDepth = 0;
        this.KIND_LABELS = KIND_LABELS;
        this.KIND_BADGES = KIND_BADGES;
        this.STATUS_LABELS = STATUS_LABELS;
    }

    get queue() {
        return this.props.queue;
    }

    get items() {
        return this.queue.state.items;
    }

    get limits() {
        return this.queue.limits;
    }

    formatBytes(n) {
        return formatBytes(n);
    }

    split(name) {
        return splitFileName(name);
    }

    usageText() {
        const c = this.queue.counts();
        const n = c.queued + c.uploading + c.done;
        return `${n}/${this.limits.max_files} tệp · ${formatBytes(this.queue.activeBytes())} / ${formatBytes(this.limits.max_total_bytes)}`;
    }

    openPicker() {
        if (this.props.disabled) {
            return;
        }
        const input = this.inputRef();
        if (input) {
            input.click();
        }
    }

    _accept(files) {
        if (this.props.disabled || !files.length) {
            return;
        }
        const added = this.queue.addFiles(files);
        if (added.length && this.props.onFilesAdded) {
            this.props.onFilesAdded(added);
        }
    }

    onPick(ev) {
        const files = Array.from(ev.target.files || []);
        ev.target.value = "";
        this._accept(files);
    }

    _hasFiles(ev) {
        return Array.from((ev.dataTransfer && ev.dataTransfer.types) || []).includes("Files");
    }

    onDragEnter(ev) {
        if (!this._hasFiles(ev)) {
            return;
        }
        ev.preventDefault();
        this._dragDepth += 1;
        this.ui.dragOver = !this.props.disabled;
    }

    onDragOver(ev) {
        if (!this._hasFiles(ev)) {
            return;
        }
        ev.preventDefault();
        ev.dataTransfer.dropEffect = this.props.disabled ? "none" : "copy";
    }

    onDragLeave() {
        this._dragDepth = Math.max(0, this._dragDepth - 1);
        if (!this._dragDepth) {
            this.ui.dragOver = false;
        }
    }

    onDrop(ev) {
        ev.preventDefault();
        this._dragDepth = 0;
        this.ui.dragOver = false;
        this._accept(Array.from((ev.dataTransfer && ev.dataTransfer.files) || []));
    }

    toggleName(item) {
        item.expanded = !item.expanded;
    }

    canPreview(item) {
        if (item.status === "failed" && NON_RETRYABLE.has(item.code)) {
            return false;
        }
        const kind = this.queue.previewKind(item);
        if (!kind) {
            return false;
        }
        return Boolean((item.attachment && item.attachment.download_url) || this.queue.localPreviewUrl(item.key));
    }

    preview(item) {
        const kind = this.queue.previewKind(item);
        const serverUrl = item.attachment && item.attachment.download_url;
        const base = { ...(item.attachment || {}), key: item.key, name: item.name, mimetype: item.mimetype, preview: kind };
        const file = viewerFile(base, serverUrl ? "" : this.queue.localPreviewUrl(item.key));
        if (file.isViewable) {
            this.fileViewer.open(file, [file]);
        }
    }

    retry(item) {
        this.queue.retry(item.key);
    }

    cancel(item) {
        this.queue.cancel(item.key);
    }

    remove(item) {
        this.queue.remove(item.key);
    }

    canRetry(item) {
        return Boolean(this.queue.canRetry(item));
    }
}

export class TpAnnAttachmentGrid extends Component {
    static template = "tp_digital_office.AnnAttachmentGrid";
    props = useProps({
        attachments: t.any(),
        title: t.string().optional("Tài liệu đính kèm"),
        compact: t.boolean().optional(false),
    });

    setup() {
        this.fileViewer = useFileViewer();
        this.KIND_LABELS = KIND_LABELS;
        this.KIND_BADGES = KIND_BADGES;
    }

    formatBytes(n) {
        return formatBytes(n);
    }

    split(name) {
        return splitFileName(name);
    }

    downloadHref(att) {
        return downloadHref(att.download_url);
    }

    preview(att) {
        const files = (this.props.attachments || []).filter((a) => a.preview).map((a) => viewerFile(a));
        const file = files.find((f) => f.id === att.id);
        if (file && file.isViewable) {
            this.fileViewer.open(file, files);
        }
    }
}
