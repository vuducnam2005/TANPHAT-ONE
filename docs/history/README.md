# docs/history/

Lịch sử chuyển nguyên văn khỏi tệp bàn giao đang dùng, để `docs/PROJECT_STATUS.md`
và `docs/CHANGELOG.md` chỉ còn phần gần đây (SOURCE-CLEANUP-002 giai đoạn 4,
`CHG-20261201-017`).

| Tệp | Nội dung |
| --- | --- |
| [PROJECT_STATUS_TO_20261127.md](PROJECT_STATUS_TO_20261127.md) | Các mục trạng thái trước 28/11/2026, cùng các bảng tổng quan, kiểm chứng, Next action và blocker ghi đến giữa tháng 11 |
| [CHANGELOG_TO_20261127.md](CHANGELOG_TO_20261127.md) | Các mục changelog từ 28/10 đến 27/11/2026 |

Nội dung không bị sửa. Chỉ đường dẫn liên kết tương đối được đổi cho đúng thư mục
mới. Bốn liên kết tới mã nguồn `tp_hr_workspace` vốn viết sai gốc cũng được sửa.
Ở `CHG-20261201-018`, các đường dẫn tới runbook đã chuyển vào
[`ops/runbooks/history/`](../../ops/runbooks/README.md) cũng được cập nhật.
Bản trước khi cắt còn nguyên trong Git:

```powershell
git show 8df4e380:docs/PROJECT_STATUS.md
git show 8df4e380:docs/CHANGELOG.md
```

## Tra cứu

```powershell
Select-String -Path docs\PROJECT_STATUS.md, docs\CHANGELOG.md, docs\history\*.md -Pattern "CHG-20261115-004"
```

## Quy tắc cắt tiếp

- Tệp chính giữ khoảng một tuần gần nhất. Khi một tệp vượt khoảng 100 KB, chuyển
  các mục cũ nhất nguyên văn sang tệp mới `<TÊN>_TO_<YYYYMMDD>.md` tại đây.
- Đổi đường dẫn tương đối cho đúng thư mục mới, rồi kiểm lại link.
- Giữ trong tệp chính dòng `Last change:`, mẫu mục changelog và các mục
  “Trạng thái tổng quan”, “Next action bắt buộc”, “Blocker/rủi ro”.
- Không sửa nội dung lịch sử để khớp hiện trạng. Ghi điều chỉnh mới vào tệp chính.

## Liên kết hỏng trong tài liệu cũ

Tài liệu lịch sử (ở đây, `docs/demo/`, `docs/reviews/`…) còn liên kết tới tệp
không còn trong cây source. Không sửa hàng loạt vì đó là bằng chứng lịch sử.

**10 prompt đã xóa trong commit `c62377a2`.** Lấy lại từ commit cha `e1dacf4d`:

```powershell
git show e1dacf4d:docs/prompts/CLAUDE_UI001_NATIVE_ODOO_DEMO.md
```

Gồm `CLAUDE_AUTH002_S1_REACT_LOGIN.md`, `CLAUDE_AUTH002_S2_NATIVE_LOGIN.md`,
`CLAUDE_DATA_PLATFORM_DISCOVERY.md`, `CLAUDE_DP001_CORRECTION.md`,
`CLAUDE_NATIVE_DATA002_AND_VI001_COMPLETE_DEMO.md`,
`CLAUDE_NATIVE_DATA003_CONNECTED_OPERATIONS.md`,
`CLAUDE_TODO001_NATIVE_PRIVATE_TASK_FIX_AND_SAMPLE.md`,
`CLAUDE_UI001_NATIVE_ODOO_DEMO.md`, `CLAUDE_UI002_DEMO_NAVIGATION.md` và
`CLAUDE_UI_HOME001_NATIVE_APP_LAUNCHER.md`.

**24 prompt được liên kết nhưng chưa từng vào Git, nay đã mất.** Chúng nằm trong kho lưu trữ của
SOURCE-CLEANUP-001, mà kho này không còn. Gồm các prompt `CLAUDE_HR_001_*`,
`CLAUDE_HR_DASH_001_*`, `CLAUDE_HR_UI_002_*`, `CLAUDE_KD_ACCESS_001/002_*`,
`CLAUDE_KD_HEAD_001_*`, `CLAUDE_KD_PROJECT_RESTRUCTURE_001`,
`CLAUDE_KD_REPORT_001_*`, `CLAUDE_KD_REPORT_UI_002_PLAN`,
`CLAUDE_KD_SCOPED_PROJECT_TASK_FOLLOWUP`, `CLAUDE_KD_UI_002…007_*`,
`CLAUDE_NATIVE_STABILIZE_001_*CORRECTION`, `CLAUDE_UI_CTR_NATIVE_001A`,
`CLAUDE_UI_HOME_002…004_*` và `CLAUDE_UI_SHELL_AUTH_001_*`. Nội dung đã làm
được ghi trong changelog, biên bản nghiệm thu và code tương ứng.

**Liên kết tới `.local/...`.** Đây là bằng chứng chỉ có trên máy local. Theo
`AGENTS.md`, chúng không được đưa vào Git. Phần lớn đã được chuyển ra archive
có manifest. Tra đường dẫn gốc trong manifest tương ứng rồi khôi phục theo
hướng dẫn đi kèm:

- `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T161514` (SOURCE-CLEANUP-002):
  `recovery-mapping.jsonl`, `RESTORE.md`.
- `D:\TANPHAT_ARCHIVE\SOURCE_CLEANUP\20261201T212152_003` (SOURCE-CLEANUP-003),
  danh sách thư mục ở `.local/source-cleanup003/batch4_5_manifest.json`.

Quy tắc giữ dữ liệu local: [TP_LOCAL_STORAGE_RETENTION.md](../operations/TP_LOCAL_STORAGE_RETENTION.md).
