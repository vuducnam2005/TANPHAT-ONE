"""Generate the DB-VN-RENAME-001 mapping appendix from the map and read-only inventories.

Usage: python report.py <out.md> name=inventory.json [name=inventory.json ...]
Inventories come from inventory.sql (captured before the migration). Only table
names, counts and sizes are written: no business data, no credentials.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
MAP = ROOT / "custom_addons/tp_core/migration_tools/db_vn_rename_map.json"


def load_inv(path):
    text = pathlib.Path(path).read_text(encoding="utf-8")
    data = json.loads(text[text.index("{"):])
    data["by_name"] = {t["name"]: t for t in data["tables"]}
    return data


def kb(n):
    return f"{(n or 0) / 1024:,.0f}"


def main():
    out = pathlib.Path(sys.argv[1])
    envs = [arg.split("=", 1) for arg in sys.argv[2:]]
    invs = [(name, load_inv(path)) for name, path in envs]
    mapping = json.loads(MAP.read_text(encoding="utf-8"))
    lines = [
        "# DB-VN-RENAME-001 — Bảng ánh xạ đầy đủ (sinh tự động)",
        "",
        f"Sinh bởi `scripts/db_vn_rename/report.py` từ `{MAP.relative_to(ROOT).as_posix()}` "
        f"(map v{mapping['map_version']}) và inventory chỉ đọc chụp **trước** migration. "
        "Số dòng là `count(*)` chính xác; dung lượng là heap+TOAST+index (KB).",
        "",
        "## Tổng quan theo môi trường (trước migration)",
        "",
        "| Môi trường | PostgreSQL | Tổng bảng public | Bảng `tp_` | Bảng `tp_` có dữ liệu | Tổng dòng `tp_` | Dung lượng `tp_` (KB) | DB size (KB) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, inv in invs:
        tabs = inv["tables"]
        lines.append(
            f"| {name} | {inv['server_version']} | {inv['total_public_tables']} | {len(tabs)} | "
            f"{sum(1 for t in tabs if t['rows'])} | {sum(t['rows'] for t in tabs):,} | "
            f"{kb(sum(t['total'] for t in tabs))} | {kb(inv['db_size'])} |"
        )
    head = "| # | Tên cũ | Tên mới | Loại | Module | Model / field |"
    sep = "|---:|---|---|---|---|---|"
    for name, _inv in invs:
        head += f" {name} dòng | {name} KB |"
        sep += "---:|---:|"
    lines += [
        "",
        "## Ánh xạ bảng (đổi tên, giữ nguyên dữ liệu, id, cột, khóa)",
        "",
        "`—` = bảng không tồn tại ở môi trường đó (module chưa cài) → `NOT_APPLICABLE`, không tạo bảng rỗng.",
        "",
        head,
        sep,
    ]
    for i, t in enumerate(sorted(mapping["tables"], key=lambda x: (x["module"], x["old"])), 1):
        owner = t.get("model") or ""
        if t.get("field"):
            owner += f".{t['field']}"
        row = f"| {i} | `{t['old']}` | `{t['new']}` | {t['kind']} | {t['module']} | {owner} |"
        for _name, inv in invs:
            src = inv["by_name"].get(t["old"])
            row += f" {src['rows']:,} | {kb(src['total'])} |" if src else " — | — |"
        lines.append(row)
    lines += [
        "",
        "## Bảng xóa (legacy, đã chứng minh không còn dùng)",
        "",
        "| Bảng | Module | Điều kiện xóa (kiểm lại lúc chạy) |" + "".join(f" {n} dòng |" for n, _ in invs),
        "|---|---|---|" + "---:|" * len(invs),
    ]
    for item in mapping["legacy_drop"]:
        name = item["name"] if isinstance(item, dict) else item
        module = item.get("module", "") if isinstance(item, dict) else ""
        row = f"| `{name}` | {module} | 0 dòng, không model/field, không FK vào, không view; không CASCADE |"
        for _n, inv in invs:
            src = inv["by_name"].get(name)
            row += f" {src['rows']:,} |" if src else " — |"
        lines.append(row)
    lines += [
        "",
        "## Bảng quan hệ ngoài tiền tố `tp_` được ghim tên cũ (không đổi)",
        "",
    ]
    for item in mapping.get("kept_non_tp_relations", []):
        name = item["relation"] if isinstance(item, dict) else item
        lines.append(f"- `{name}`")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(mapping['tables'])} tables)")


if __name__ == "__main__":
    main()
