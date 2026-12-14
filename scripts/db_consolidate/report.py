"""DB-CONSOLIDATE-001: build the per-table inventory and decision document from read-only captures.

Usage: python report.py <capture_dir> <custom_addons_dir> <out_md>
<capture_dir> holds inv_<env>.json (registry_inventory.py) and sizes_<env>.json (inventory_sizes.sql)
for env in tp_tanphat_dev, tp_tanphat_test, dev, prod. Only reads files; writes one Markdown file.
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict

ENVS = [("tp_tanphat_dev", "Laptop dev"), ("tp_tanphat_test", "Laptop test"), ("dev", "DEV/REVIEW"), ("prod", "Production")]

CLASS_LABEL = {
    "A": "A. Nghiệp vụ chính",
    "B": "B. Chi tiết / quan hệ",
    "C": "C. Lịch sử / nhật ký",
    "D": "D. Tạm / đồng bộ / kỹ thuật",
    "E": "E. Có thể gộp",
    "F": "F. Có thể loại bỏ",
    "G": "G. Chờ quyết định nghiệp vụ",
}

HISTORY = re.compile(r"\.(event|history|audit|log|snapshot|version|revision|baseline|update|ack|review)(\.|$)|"
                     r"milestone\.log|employee\.audit|data\.admin\.log|ai\.audit\.log|department\.role\.event|"
                     r"delegation\.history|announcement\.history|head\.event|history\.change|operation\.log")
TECH = {
    "tp.hr.import.batch": "Đợt nhập Excel nhân sự: giữ tệp gốc, checksum, kết quả; nhân viên trỏ về đợt nhập.",
    "tp.hr.import.line": "Dòng xem trước/đã áp dụng của đợt nhập nhân sự: bằng chứng tạo/bỏ qua, chống nhập trùng.",
    "tp.partner.import.batch": "Đợt nhập danh bạ CRM: giữ tệp, kết quả, truy vết.",
    "tp.partner.import.line": "Dòng truy vết nhập CRM, gồm dòng chờ đối chiếu; không nhập lại Excel.",
    "tp.equipment.import.batch": "Đợt đối chiếu nguồn thiết bị.",
    "tp.equipment.import.line": "Dòng đối chiếu nguồn thiết bị (có màn hình riêng).",
    "tp.equipment.import.column": "Ánh xạ cột tệp nguồn thiết bị.",
    "tp.equipment.import.alias": "Tên nguồn đã xác nhận theo ID (chống ghép sai).",
    "tp.hr.attendance.enti.day": "Dữ liệu gốc theo ngày từ máy chấm công (raw, hash, trạng thái áp dụng).",
    "tp.hr.attendance.enti.employee.image": "Trạng thái đồng bộ ảnh từ máy chấm công theo khóa máy; ảnh nằm ở ir_attachment.",
    "tp.hr.attendance.source.code": "Ánh xạ mã trên máy -> nhân viên đã được quản trị xác nhận.",
    "tp.hr.attendance.event": "Sự kiện vào/ra thô nhận qua API máy (đường nhận dữ liệu thứ hai).",
    "tp.hr.attendance.source": "Cấu hình nguồn máy chấm công và cron đồng bộ.",
    "tp.contract.outbox": "Hàng đợi thông báo hợp đồng (outbox).",
    "tp.contract.idempotency": "Khóa chống lặp thao tác hợp đồng.",
    "tp.nas.folder.job": "Hàng đợi tác vụ tạo thư mục NAS.",
    "tp.ai.usage.counter": "Bộ đếm giới hạn tần suất Trợ lý AI.",
    "tp.kd.dataset": "Sổ nguồn gốc bộ dữ liệu mẫu KD (kỹ thuật).",
    "tp.kd.dataset.entry": "Sổ đăng ký bản ghi của bộ dữ liệu mẫu KD (kỹ thuật).",
}
GATED = {
    "tp.field.checkin": "Tính năng chấm công GPS/Selfie đã dựng sẵn nhưng bị khóa bằng tham số `tp_attendance.field_gps_enabled` "
                        "cho tới khi có quy chế; 0 dòng ở mọi môi trường. Xóa = bỏ tính năng: cần quyết định nghiệp vụ.",
    "tp.kd.dataset": "Bộ dữ liệu mẫu KD (2 bộ, tạo 2026-11-06) còn trên Production; nhiều dòng đăng ký trỏ tới bản ghi mẫu "
                     "đã bị xóa. Dọn dữ liệu mẫu là việc riêng, cần quyết định.",
    "tp.kd.dataset.entry": "Như `tp.kd.dataset`.",
}
SESSION_TABLE = "tp_phien_dang_nhap_hieu_luc"
SPECIFIC = {
    "tp.hr.attendance.day": "Ngày công hiệu lực sau điều chỉnh, nguồn của bảng công/Excel. Prod: 20/1715 ngày lấy theo điều chỉnh "
                            "đã duyệt, khác giá trị gốc của máy: không gộp với dữ liệu gốc.",
    "tp.hr.attendance.session": "Các lần vào/ra theo ngày (nhiều phiên/ngày được hỗ trợ), giữ phiên bị thay thế "
                                "(`superseded_by_id`, `active`) làm lịch sử điều chỉnh.",
    "tp.hr.attendance.correction": "Đề nghị điều chỉnh/nghỉ/muộn: giá trị trước/sau, người duyệt, lý do, liên kết `tp.request`, "
                                   "thùng rác và nhật ký quản trị dữ liệu trỏ tới.",
    "tp.hr.employee.audit": "Nhật ký xóa hồ sơ và sửa mã nhân viên (503 dòng Prod).",
    "tp.request": "Hồ sơ yêu cầu phê duyệt; 23/42 dòng Prod đang ở thùng rác (ẩn khỏi ORM theo nghiệp vụ).",
}


def load(capture_dir, prefix, env):
    path = os.path.join(capture_dir, f"{prefix}_{env}.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def sql_ref_counts(addons_dir, tables):
    counts = Counter()
    pat = re.compile(r"\b(" + "|".join(sorted(map(re.escape, tables), key=len, reverse=True)) + r")\b")
    for dp, _dn, fn in os.walk(addons_dir):
        norm = dp.replace("\\", "/")
        if "/tests" in norm or "__pycache__" in norm or "/migrations" in norm:
            continue
        for f in fn:
            if not f.endswith(".py"):
                continue
            with open(os.path.join(dp, f), encoding="utf-8", errors="ignore") as fh:
                src = fh.read()
            for line in src.splitlines():
                if "_table" in line or "fields.Many2many" in line:
                    continue
                for m in pat.findall(line):
                    counts[m] += 1
    return counts


def classify_model(m):
    name = m["model"]
    if name in GATED:
        return "G"
    if m["transient"]:
        return "D"
    if name in TECH:
        return "D"
    if HISTORY.search(name):
        return "C"
    if name.endswith((".amount", ".line", ".step", ".value", ".field", ".section", ".content", ".code",
                      ".recipient", ".grant", ".follower.rule", ".favorite", ".bookmark", ".action.item", ".software",
                      ".meter", ".participation", ".assignment", ".chunk", ".message", ".minute")):
        return "B"
    return "A"


def reason(cls, m):
    name = m["model"]
    if name in GATED:
        return GATED[name]
    if name in SPECIFIC:
        return SPECIFIC[name]
    if cls == "D" and m.get("transient"):
        return "Bảng của hộp thoại (TransientModel): Odoo bắt buộc có bảng; bỏ = bỏ hộp thoại."
    if name in TECH:
        return TECH[name]
    if name.endswith(".amount"):
        return "Tách số tiền sang bảng riêng để phân quyền xem tiền khác bản ghi chính: không gộp."
    if cls == "C":
        return "Lịch sử/nhật ký bất biến, khác vòng đời với bản ghi hiện hành: không gộp."
    if cls == "B":
        return "Bảng con/chi tiết của bản ghi cha (một-nhiều): không gộp header/lines."
    return "Đối tượng nghiệp vụ riêng có màn hình/quyền riêng."


def fmt_kb(n):
    return f"{(n or 0) / 1024:.0f}"


def main(capture_dir, addons_dir, out_md):
    inv = {e: load(capture_dir, "inv", e) for e, _ in ENVS}
    siz = {e: {t["name"]: t for t in load(capture_dir, "sizes", e)["tables"]} for e, _ in ENVS}
    prod = inv["prod"]
    # union of tables over envs (test has the most); prod registry is the reference for ownership
    entries = {}
    for env, _ in reversed(ENVS):
        for m in inv[env]["models"]:
            entries.setdefault(m["table"], {"kind": "transient" if m["transient"] else "model", "m": m})
        for r in inv[env]["relations"]:
            entries.setdefault(r["table"], {"kind": "m2m", "r": r})
        for t, _n in inv[env]["unowned_tables"]:
            entries.setdefault(t, {"kind": "raw"})
    owner_transient = {m["model"] for m in prod["models"] if m["transient"]}
    sqlrefs = sql_ref_counts(addons_dir, list(entries))

    rows = []
    for table in sorted(entries):
        e = entries[table]
        cnt = [siz[env].get(table, {}).get("rows") for env, _ in ENVS]
        ps = siz["prod"].get(table) or siz["tp_tanphat_test"].get(table) or {}
        fk_in = len(ps.get("fk_in") or [])
        if e["kind"] in ("model", "transient"):
            m = e["m"]
            cls = classify_model(m)
            model, addon, purpose = m["model"], m["module"], m["description"]
            kind = "Tạm (wizard)" if m["transient"] else "Model"
            use = f"act {m['actions']} · menu {m['menus']} · cron {m['crons']} · view {m['views']}"
            inc = len([i for i in m["incoming"] if i[3] and i[2] != "one2many"])
            why = reason(cls, m)
        elif e["kind"] == "m2m":
            d0 = e["r"]["defs"][0]
            model = ", ".join(f"{x['model']}.{x['field']}" for x in e["r"]["defs"])
            addon, purpose = d0["module"], d0.get("string") or ""
            kind = "Quan hệ n-n"
            cls = "D" if d0["model"] in owner_transient else "B"
            use, inc = "field Many2many", 0
            why = ("Quan hệ của hộp thoại: theo hộp thoại." if cls == "D"
                   else "ORM bắt buộc một bảng cho mỗi field Many2many lưu trữ; gộp = đổi cấu trúc quan hệ.")
        else:
            model, addon, kind, cls, use, inc = "(SQL thuần)", "tp_web_login/tp_core", "Kỹ thuật", "D", "session guard", 0
            purpose = "Phiên đăng nhập đang hiệu lực (một phiên mỗi tài khoản)" if table == SESSION_TABLE else "Bảng không có model"
            why = ("Tạo bằng SQL trong cơ chế một phiên đăng nhập; không phải model." if table == SESSION_TABLE
                   else "Không còn model sở hữu; chỉ có trên môi trường thử, xem mục bảng lạ.")
        rows.append({"table": table, "model": model, "addon": addon, "purpose": purpose, "kind": kind, "cls": cls,
                     "cnt": cnt, "ps": ps, "fk_in": fk_in, "inc": inc, "use": use, "sql": sqlrefs.get(table, 0),
                     "why": why})

    out = []
    w = out.append
    w("# DB-CONSOLIDATE-001 — Kiểm kê và quyết định từng bảng `tp_`")
    w("")
    w("Tệp sinh tự động bởi `scripts/db_consolidate/report.py` từ ảnh chụp chỉ đọc ngày 2026-12-14. "
      "Không sửa tay; chạy lại script khi cần cập nhật.")
    w("")
    w("## 1. Số bảng theo môi trường")
    w("")
    w("| Môi trường | Database | PostgreSQL | Bảng `tp_` | Model lưu | Tạm (wizard) | Quan hệ n-n | SQL thuần | View/MV `tp_` | Partition | Bảng public | Dung lượng `tp_` (KB) | Database (MB) |")
    w("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for env, label in ENVS:
        d = inv[env]
        sz = load(capture_dir, "sizes", env)
        nper = sum(1 for m in d["models"] if not m["transient"])
        ntr = sum(1 for m in d["models"] if m["transient"])
        w(f"| {label} | `{d['database']}` | {d['server_version'].split(' ')[0]} | {d['tp_tables']} | {nper} | {ntr} | "
          f"{len(d['relations'])} | {len(d['unowned_tables'])} | {len(d['tp_views'])} | {d['partitions']} | {d['public_tables']} | "
          f"{sum(t['total'] for t in sz['tables']) // 1024} | {sz['db_size'] // 1048576} |")
    w("")
    w("Số bảng khác nhau do module cài đặt, không do migration: laptop dev chưa cài tp_data_admin, tp_digital_office, "
      "tp_enterprise_governance, tp_enterprise_ops, tp_hr_bank, tp_partner, tp_personal_tools, tp_request. "
      "Laptop test, DEV và Production cài cùng bộ module, cùng phiên bản. Laptop test có thêm `tp_meeting_employee_rel` "
      "(bảng quan hệ cũ không còn model, chỉ có trên DB thử; không thuộc migration).")
    w("")
    w("## 2. Phân loại (Production)")
    w("")
    prod_tables = {t for t in siz["prod"]}
    cc = Counter(r["cls"] for r in rows if r["table"] in prod_tables)
    w("| Nhóm | Số bảng |")
    w("|---|---:|")
    for k in "ABCDEFG":
        w(f"| {CLASS_LABEL[k]} | {cc.get(k, 0)} |")
    w(f"| **Tổng** | **{sum(cc.values())}** |")
    w("")
    w("Nhóm E và F rỗng: không bảng nào đủ bằng chứng để gộp hay xóa an toàn theo quy tắc của nhiệm vụ "
      "(xem `TP_DB_CONSOLIDATE_001.md`).")
    w("")
    w("## 3. Từng bảng")
    w("")
    w("Cột dòng: Laptop dev / Laptop test / DEV / Production (`–` = không có bảng). "
      "KB = Production (heap / TOAST / index). FK vào = khóa ngoại từ bảng khác. "
      "Field vào = field many2one/many2many lưu trữ trỏ tới model. SQL = số dòng mã Python (ngoài test, migration) nhắc tên bảng.")
    w("")
    groups = defaultdict(list)
    for r in rows:
        groups[r["addon"]].append(r)
    for addon in sorted(groups):
        w(f"### {addon} ({len(groups[addon])})")
        w("")
        w("| Bảng | Model | Mục đích | Loại | Nhóm | Dòng | KB | FK vào | Field vào | Dùng bởi | SQL | Quyết định và căn cứ |")
        w("|---|---|---|---|---|---|---|---:|---:|---|---:|---|")
        for r in groups[addon]:
            cnt = " / ".join("–" if c is None else str(c) for c in r["cnt"])
            ps = r["ps"]
            kb = f"{fmt_kb(ps.get('heap'))} / {fmt_kb(ps.get('toast'))} / {fmt_kb(ps.get('indexes_size'))}" if ps else "–"
            purpose = (r["purpose"] or "").replace("|", "/")
            w(f"| `{r['table']}` | `{r['model']}` | {purpose} | {r['kind']} | {r['cls']} | {cnt} | {kb} | {r['fk_in']} | "
              f"{r['inc']} | {r['use']} | {r['sql']} | Giữ. {r['why']} |")
        w("")
    with open(out_md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out) + "\n")
    print("rows", len(rows), "prod classes", dict(cc))


if __name__ == "__main__":
    main(*sys.argv[1:4])
