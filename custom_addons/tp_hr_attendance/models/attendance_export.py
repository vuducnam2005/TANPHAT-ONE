"""Attendance workbook "Report" matching the TANPHAT ONE timesheet template.

Pure layout and calculation helpers (no ORM): ``attendance_overview`` prepares one report dict from the
canonical backend figures and this module builds a single-sheet ``.xlsx`` named ``Report``.

Structure:
- Row 2: ``BẢNG CÔNG THÁNG``
- Row 3: ``Từ ngày dd/mm/yyyy - Đến ngày dd/mm/yyyy``
- Rows 5-6: two-tier header (STT, Mã nhân viên, Tên nhân viên, ID, Chức vụ, Vào/Ra, day number + weekday,
  Đi muộn [Lần, Phút], Số ngày, Ghi chú)
- Department group banner rows followed by two consecutive rows (Vào / Ra) per employee; identity, summary
  and note cells are vertically merged across the two rows so row 2 stays blank and values never repeat.
"""
import re
from datetime import date, time
from io import BytesIO
from math import ceil

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from .attendance_logic import WEEKDAY_LABELS, xlsx_safe

FONT_NAME = 'Times New Roman'
HEADER_FILL = 'F2F2F2'
GROUP_FILL = 'F5F5F5'
GRID = Side(style='thin', color='000000')
BORDER = Border(left=GRID, right=GRID, top=GRID, bottom=GRID)
CENTER = Alignment(horizontal='center', vertical='center')
CENTER_WRAP = Alignment(horizontal='center', vertical='center', wrap_text=True)
LEFT = Alignment(horizontal='left', vertical='center')
LEFT_WRAP = Alignment(horizontal='left', vertical='center', wrap_text=True)

HEADER_ROW = 5             # rows 5-6: two-tier header; data starts at row 7
IDENTITY = ('STT', 'Mã nhân viên', 'Tên nhân viên', 'ID', 'Chức vụ', 'Vào/Ra')
IDENTITY_WIDTHS = (5, 13, 26, 8, 16, 7)
DAY_WIDTH = 6.5
LATE_COUNT_WIDTH = 7
LATE_MIN_WIDTH = 8
WORKED_DAYS_WIDTH = 9
NOTE_WIDTH = 38
NOTE_MAX_WIDTH = 56
DAYS_PER_PAGE = 16
NON_WORKED_STATES = ('future', 'off', 'rest', 'leave', 'absent', 'no_punch', 'no_source')
SOURCE_NAMES = {
    'enti': 'Máy chấm công',
    'device': 'Máy chấm công trực tiếp',
    'excel': 'Tổng hợp phiên vào-ra',
    'correction': 'Điều chỉnh đã duyệt',
    'api': 'Máy chấm công',
}
NOTE_DATES = 8


def _fill(color):
    return PatternFill('solid', start_color=color, end_color=color)


def _font(bold=False, color='000000', size=9, italic=False):
    return Font(name=FONT_NAME, size=size, bold=bold, italic=italic, color=color)


def as_time(text):
    """``'08:05'`` or ``'08:05:30'`` -> ``time(8, 5)``; ``None`` when blank or invalid."""
    try:
        raw = str(text or '').strip()
        if not raw:
            return None
        if 'T' in raw or ' ' in raw:
            raw = raw.replace('T', ' ').split(' ', 1)[1]
        parts = raw.split(':')
        if len(parts) < 2:
            return None
        hour, minute = int(parts[0]), int(parts[1])
        return time(hour, minute)
    except (TypeError, ValueError):
        return None


def format_clock(text):
    """Normalize a clock string to ``HH:mm`` (no seconds, no datetime); ``''`` when empty."""
    parsed = as_time(text)
    return f'{parsed.hour:02d}:{parsed.minute:02d}' if parsed else ''


def _machine_id_value(raw):
    text = str(raw or '').strip()
    if not text:
        return ''
    return int(text) if text.isdigit() else text


def worked_days_count(cells):
    """Count unique worked scheduled days without double-counting swapped-off days; counts approved comp/swap-in days even on Sunday."""
    count = 0
    for day in sorted(cells):
        cell = cells[day] or {}
        swap_role = cell.get('swap_role') or ''
        # Swapped-off date transferred to another replacement day -> do not double count!
        if swap_role == 'swapped_off':
            continue
        if day.weekday() == 6 and swap_role != 'swapped_in':
            continue
        if cell.get('state') in NON_WORKED_STATES:
            continue
        if as_time(cell.get('in')) is not None or as_time(cell.get('out')) is not None:
            count += 1
    return count


def export_late_totals(cells, view=None, start_hour=8.5, today=None):
    """Return ``(late_count, late_minutes)`` as non-negative integers.

    Uses exact pre-aggregated source totals when available (e.g. historical Excel period totals); otherwise
    uses ENTI daily ``late`` minutes when present and falls back to ``clock_in - start_hour`` (default 08:30)
    for scheduled non-Sunday working days that have a check-in clock.
    """
    view = view or {}
    if view.get('state') == 'exact' and view.get('source') not in ('', 'device', None):
        return max(0, round(view.get('count') or 0)), max(0, round(view.get('minutes') or 0))

    ref_minutes = round(start_hour * 60)
    count = 0
    minutes = 0
    for day in sorted(cells):
        if day.weekday() == 6 or (today and day > today):
            continue
        cell = cells[day] or {}
        if cell.get('state') in NON_WORKED_STATES:
            continue
        if not cell.get('scheduled', True):
            continue
        t_in = as_time(cell.get('in'))
        if t_in is None:
            continue
        if cell.get('late_effective_actual') is not None:
            late_min = max(0, round(cell['late_effective_actual']))
        elif cell.get('late') is not None:
            late_min = max(0, round(cell['late']))
        else:
            late_min = max(0, (t_in.hour * 60 + t_in.minute) - ref_minutes)
        if late_min > 0:
            count += 1
            minutes += late_min
    return count, minutes


def _dates(days):
    shown = ', '.join(f'{day:%d/%m}' for day in days[:NOTE_DATES])
    return shown + (f' … (+{len(days) - NOTE_DATES})' if len(days) > NOTE_DATES else '')


def _norm_note_key(text):
    """Canonical comparison key so identical notes are never duplicated across refresh/sync/merge."""
    return re.sub(r'\s+', ' ', str(text or '')).strip().rstrip('.').lower()


def _format_vn_short_date(value):
    if not value:
        return '—'
    if isinstance(value, date):
        return value.strftime('%d/%m/%Y')
    raw = str(value).strip()
    if len(raw) >= 10 and raw[4] == '-' and raw[7] == '-':
        return f'{raw[8:10]}/{raw[5:7]}/{raw[0:4]}'
    return raw


def compose_day_note_entries(cell, work_date=None, today=None):
    """Single canonical backend generator of per-day business notes (privacy-safe, deduplicated).

    Combines approved effective requests (linked by employee, date, scope, request ID & decision version)
    with any preserved manual/other-source note. NEVER includes private description/reason, medical details,
    or attachment filenames, and NEVER fabricates attendance punches.
    """
    if not cell:
        return []
    entries = []
    seen_req_keys = set()
    seen_texts = set()
    is_future = bool(work_date and today and work_date > today)

    def _add(source, text, *, request_id=None, version=None, code='', handler_kind='', scope=''):
        clean = re.sub(r'\s+', ' ', str(text or '')).strip()
        if not clean:
            return
        req_key = (source, request_id, version, handler_kind, scope) if request_id else None
        if req_key and req_key in seen_req_keys:
            return
        text_key = _norm_note_key(clean)
        if text_key in seen_texts:
            return
        if req_key:
            seen_req_keys.add(req_key)
        seen_texts.add(text_key)
        entries.append({
            'source': source,
            'request_id': request_id,
            'version': version,
            'code': code or '',
            'handler_kind': handler_kind or '',
            'scope': scope or '',
            'text': clean,
        })

    # 1. Approved Leave / Business Trip / Onsite Work
    leave_unit = cell.get('leave_unit') or ''
    is_trip = bool(cell.get('is_business_trip'))
    leave_reqs = list(cell.get('leave_requests') or [])
    primary_leave_req = leave_reqs[0] if leave_reqs else {}
    has_leave = bool(is_trip or leave_unit in ('full_day', 'half_morning', 'half_afternoon') or cell.get('state') == 'leave')
    if has_leave:
        if is_trip:
            trip_kind = cell.get('trip_kind') or primary_leave_req.get('trip_kind') or 'business_trip'
            trip_txt = 'Làm việc ngoài VP đã duyệt' if trip_kind == 'onsite_work' else 'Công tác đã duyệt'
            if cell.get('in') or cell.get('out'):
                trip_txt = f"{trip_txt} (chấm thực tế {cell.get('in') or '—'}–{cell.get('out') or '—'})"
            _add(
                'tp_request' if primary_leave_req.get('id') else 'hr_leave',
                trip_txt,
                request_id=primary_leave_req.get('id'),
                version=primary_leave_req.get('version'),
                code=primary_leave_req.get('code', ''),
                handler_kind='business_trip',
                scope=trip_kind,
            )
        else:
            custom_leave = (cell.get('leave_custom_label') or '').strip()
            if custom_leave:
                leave_txt = custom_leave
                scope = leave_unit or 'full_day'
            elif cell.get('leave_combined_halves'):
                leave_txt = 'Nghỉ phép đã duyệt — cả ngày (sáng + chiều)'
                scope = 'full_day'
            elif leave_unit == 'half_morning':
                leave_txt = 'Nghỉ phép đã duyệt — buổi sáng'
                scope = 'half_morning'
            elif leave_unit == 'half_afternoon':
                leave_txt = 'Nghỉ phép đã duyệt — buổi chiều'
                scope = 'half_afternoon'
            else:
                leave_txt = 'Nghỉ phép đã duyệt — cả ngày'
                scope = 'full_day'
            _add(
                'tp_request' if primary_leave_req.get('id') else 'hr_leave',
                leave_txt,
                request_id=primary_leave_req.get('id'),
                version=primary_leave_req.get('version'),
                code=primary_leave_req.get('code', ''),
                handler_kind=primary_leave_req.get('handler_kind') or 'leave_request',
                scope=scope,
            )
        if cell.get('tp_leave_conflict'):
            in_t = cell.get('in') or '—'
            out_t = cell.get('out') or '—'
            _add(
                'system',
                f'Cần kiểm tra: có giờ chấm thực tế {in_t}–{out_t} trong thời gian nghỉ đã duyệt',
                handler_kind='leave_conflict',
                scope=leave_unit or 'full_day',
            )

    # 2. Approved Late Arrival (never fabricates punch-in; distinguishes allowed vs actual & overage)
    lreq = cell.get('late_request')
    if lreq:
        approved_min = max(0, int(lreq.get('approved_minutes') or 0))
        exp_time = (lreq.get('expected_time') or '').strip()
        base = (
            f'Xin đi muộn đã duyệt: đến {exp_time}, cho phép {approved_min} phút'
            if exp_time else f'Xin đi muộn đã duyệt: cho phép {approved_min} phút'
        )
        if is_future:
            late_txt = base
        elif not cell.get('in'):
            late_txt = f'{base} (chưa chấm vào)'
        elif cell.get('late_actual') is not None:
            actual_int = max(0, int(cell['late_actual']))
            unexc = max(0, int(cell.get('late_unexcused') or 0))
            if unexc > 0:
                late_txt = f'{base} (thực tế {actual_int} phút, vượt {unexc} phút)'
            elif actual_int > 0:
                late_txt = f'{base} (thực tế {actual_int} phút, trong hạn mức)'
            else:
                late_txt = f'{base} (đến đúng giờ)'
        else:
            late_txt = base
        _add(
            'tp_request',
            late_txt,
            request_id=lreq.get('id'),
            version=lreq.get('version'),
            code=lreq.get('code', ''),
            handler_kind='late_arrival',
            scope='late_arrival',
        )

    # 3. Approved Early Leave
    ereq = cell.get('early_request')
    if ereq:
        approved_e = max(0, int(ereq.get('approved_minutes') or 0))
        exp_e = (ereq.get('expected_time') or '').strip()
        base_e = (
            f'Xin về sớm đã duyệt: lúc {exp_e}, cho phép {approved_e} phút'
            if exp_e else f'Xin về sớm đã duyệt: cho phép {approved_e} phút'
        )
        if is_future:
            early_txt = base_e
        elif not cell.get('out'):
            early_txt = f'{base_e} (chưa chấm ra)'
        elif cell.get('early_actual') is not None:
            act_e = max(0, int(cell['early_actual']))
            unexc_e = max(0, int(cell.get('early_unexcused') or 0))
            if unexc_e > 0:
                early_txt = f'{base_e} (thực tế {act_e} phút, vượt {unexc_e} phút)'
            elif act_e > 0:
                early_txt = f'{base_e} (thực tế {act_e} phút, trong hạn mức)'
            else:
                early_txt = f'{base_e} (về đúng giờ)'
        else:
            early_txt = base_e
        _add(
            'tp_request',
            early_txt,
            request_id=ereq.get('id'),
            version=ereq.get('version'),
            code=ereq.get('code', ''),
            handler_kind='early_leave',
            scope='early_leave',
        )

    # 4. Approved Overtime (strictly separates planned vs actual punched overlap)
    ot_p = int(cell.get('ot_planned_minutes') or 0)
    if ot_p > 0:
        ot_reqs = list(cell.get('ot_requests') or [])
        first_ot = ot_reqs[0] if ot_reqs else {}
        ot_a = cell.get('ot_actual_minutes')
        if ot_a is not None:
            ot_txt = f'Tăng ca đã duyệt: cho phép {ot_p} phút (thực tế {int(ot_a)} phút)'
        elif is_future:
            ot_txt = f'Tăng ca đã duyệt: cho phép {ot_p} phút'
        else:
            ot_txt = f'Tăng ca đã duyệt: cho phép {ot_p} phút (chưa đủ giờ đối chiếu)'
        _add(
            'tp_request',
            ot_txt,
            request_id=first_ot.get('id'),
            version=first_ot.get('version'),
            code=first_ot.get('code', ''),
            handler_kind='overtime_request',
            scope='overtime',
        )

    # 5. Approved Shift Swap / Comp Work
    swap_info = cell.get('swap_info') or {}
    swap_role = swap_info.get('role') or cell.get('swap_role') or ''
    if swap_role:
        if swap_role == 'swapped_off':
            to_lbl = _format_vn_short_date(swap_info.get('to_date'))
            swap_txt = f'Đổi ca / làm bù đã duyệt: chuyển sang {to_lbl}'
            if not is_future and (cell.get('in') or cell.get('out')):
                swap_txt += f" (chấm thực tế {cell.get('in') or '—'}–{cell.get('out') or '—'}, không tính trùng công)"
        elif swap_role == 'swapped_in':
            fr_lbl = _format_vn_short_date(swap_info.get('from_date'))
            swap_txt = f'Đổi ca / làm bù đã duyệt: làm thay ngày {fr_lbl}'
        elif swap_role == 'same_day_shift':
            to_shift = (swap_info.get('to_shift') or '—').strip()
            swap_txt = f'Đổi ca / làm bù đã duyệt: ca {to_shift}'
        else:
            swap_txt = f"Đổi ca / làm bù đã duyệt: {cell.get('swap_note') or swap_role}"
        _add(
            'tp_request',
            swap_txt,
            request_id=swap_info.get('id'),
            version=swap_info.get('version'),
            code=swap_info.get('code', ''),
            handler_kind='shift_swap',
            scope=swap_role,
        )

    # 6. Preserved manual / other-source note (appended without overwriting or duplicating)
    raw_manual = str(cell.get('manual_note') or '').strip()
    if raw_manual:
        for line in raw_manual.splitlines():
            clean_line = line.strip()
            if clean_line:
                _add('manual', clean_line, handler_kind='manual', scope='manual')

    return entries


def compose_day_note(cell, work_date=None, today=None):
    """Canonical single-day note text shared by Web (Công của tôi, Bảng công, Chi tiết) and Excel."""
    entries = compose_day_note_entries(cell, work_date=work_date, today=today)
    return '\n'.join(entry['text'] for entry in entries)


def _with_period(text):
    clean = str(text or '').strip()
    if not clean:
        return ''
    return clean if clean.endswith(('.', '!', '?')) else f'{clean}.'


def person_note(
    cells, late=None, absence=None, archived=False, *,
    duplicate_days=None, today=None, include_adjustments=False,
):
    """Canonical Vietnamese note for one employee across ``cells`` (identical on Web sheet & Excel)."""
    ordered = sorted(cells.items())
    is_single_day = len(ordered) == 1
    parts = []
    seen_lines = set()

    def _push(line):
        clean = str(line or '').strip()
        if not clean:
            return
        key = _norm_note_key(clean)
        if key not in seen_lines:
            seen_lines.add(key)
            parts.append(clean)

    # 1. Approved request notes & preserved manual notes (chronological, never truncated within period)
    for day, cell in ordered:
        if cell.get('note_suppressed'):
            continue
        entries = cell.get('request_notes')
        if entries is None:
            entries = compose_day_note_entries(cell, work_date=day, today=today)
        day_texts = []
        day_seen = set()
        for entry in entries:
            txt = (entry.get('text') if isinstance(entry, dict) else str(entry)).strip()
            tkey = _norm_note_key(txt)
            if txt and tkey not in day_seen:
                day_seen.add(tkey)
                day_texts.append(txt)
        if not day_texts:
            continue
        if is_single_day:
            for txt in day_texts:
                _push(txt)
        else:
            combined = '; '.join(t.rstrip('.') for t in day_texts)
            _push(f'{day:%d/%m}: {_with_period(combined)}')

    # 2. Data-quality / operational checks (preserved consistently with attendance audit rules)
    missing_in = [day for day, cell in ordered
                  if cell.get('state') in ('missing', 'review') and as_time(cell.get('in')) is None]
    missing_out = [day for day, cell in ordered
                   if cell.get('state') in ('missing', 'review')
                   and as_time(cell.get('in')) is not None and as_time(cell.get('out')) is None]
    anomaly = [day for day, cell in ordered
               if cell.get('state') == 'review' and not cell.get('tp_leave_conflict')
               and as_time(cell.get('in')) is not None and as_time(cell.get('out')) is not None]
    dup_days = sorted(duplicate_days or ())

    if missing_in:
        _push(f'Thiếu giờ vào: {_dates(missing_in)}')
    if missing_out:
        _push(f'Thiếu giờ ra: {_dates(missing_out)}')
    if anomaly:
        _push(f'Có dữ liệu bất thường: {_dates(anomaly)}')
    if dup_days:
        _push(f'Có bản ghi trùng cần đối chiếu: {_dates(dup_days)}')

    if include_adjustments:
        cleared_days = [
            day for day, cell in ordered
            if cell.get('cleared') and not cell.get('suppress_adjustment_note')
        ]
        corrected_days = [
            day for day, cell in ordered
            if cell.get('source') == 'correction' and not cell.get('cleared')
            and not cell.get('suppress_adjustment_note')
            and (as_time(cell.get('in')) is not None or as_time(cell.get('out')) is not None)
        ]
        if cleared_days:
            _push(f'Đã xóa công: {_dates(cleared_days)}')
        if corrected_days:
            _push(f'Đã điều chỉnh công: {_dates(corrected_days)}')

    if not parts and worked_days_count(cells) == 0:
        past_workdays = [day for day, cell in ordered
                         if day.weekday() != 6 and (not today or day <= today)
                         and cell.get('state') in ('absent', 'no_punch', 'no_source')]
        if past_workdays:
            _push('Không có dữ liệu trong kỳ')

    if archived:
        _push('Hồ sơ đã lưu trữ')
    return '\n'.join(parts)


def _style(cell, *, font=None, fill=None, align=CENTER, border=True, number_format=None):
    cell.font = font or _font()
    if fill:
        cell.fill = _fill(fill)
    cell.alignment = align
    if border:
        cell.border = BORDER
    if number_format:
        cell.number_format = number_format


def _put(sheet, row, column, value, **style):
    safe_val = value if isinstance(value, (date, time)) else xlsx_safe(value)
    if isinstance(safe_val, str) and not safe_val:
        safe_val = None
    cell = sheet.cell(row, column, safe_val)
    _style(cell, **style)
    return cell


def _merge(sheet, first_row, first_col, last_row, last_col, value, **style):
    """Merge cells and apply uniform border/style across every cell in the merged region."""
    for row in range(first_row, last_row + 1):
        for column in range(first_col, last_col + 1):
            _style(sheet.cell(row, column), **style)
    if (first_row, first_col) != (last_row, last_col):
        sheet.merge_cells(start_row=first_row, start_column=first_col, end_row=last_row, end_column=last_col)
    return _put(sheet, first_row, first_col, value, **style)


def _pair_row_height(name_text, job_text, note_text, name_width, job_width, note_width):
    """Compute height per row of a 2-row employee block so wrapped Vietnamese text never clips."""
    def _line_count(text, width):
        if not text:
            return 1
        # Vietnamese diacritics & Times New Roman 9pt need a slight safety margin (~0.84 chars/unit).
        eff = max(10, width * 0.84)
        return sum(max(1, ceil(len(part) / eff)) for part in str(text).split('\n'))

    max_lines = max(
        _line_count(name_text, name_width),
        _line_count(job_text, job_width),
        _line_count(note_text, note_width),
    )
    return max(16.0, ceil((max_lines * 14.5) / 2) + 3.0)


def _print_setup(sheet, title_rows, title_cols, pages_wide, print_area):
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    sheet.page_setup.fitToWidth = pages_wide
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = title_rows
    if title_cols:
        sheet.print_title_cols = title_cols
    sheet.print_area = print_area
    sheet.print_options.horizontalCentered = True
    sheet.page_margins.left = sheet.page_margins.right = 0.3
    sheet.page_margins.top = sheet.page_margins.bottom = 0.4
    sheet.oddFooter.center.text = 'Trang &P / &N'
    sheet.sheet_view.zoomScale = 100


def _report_sheet(sheet, report):
    days = report['days']
    first_day = len(IDENTITY) + 1
    late_col = first_day + len(days)
    days_col = late_col + 2
    note_col = days_col + 1
    last_col = note_col

    # ---- rows 1-4: minimalist title block matching sample template
    sheet.row_dimensions[1].height = 10
    _merge(sheet, 2, 1, 2, last_col, report.get('title') or 'BẢNG CÔNG THÁNG',
           font=_font(True, size=14), align=CENTER, border=False)
    sheet.row_dimensions[2].height = 24
    _merge(sheet, 3, 1, 3, last_col, report['period'],
           font=_font(True, size=10), align=CENTER, border=False)
    sheet.row_dimensions[3].height = 18
    sheet.row_dimensions[4].height = 8

    # ---- rows 5-6: two-tier table header
    head_font = _font(True, size=9)
    top, bottom = HEADER_ROW, HEADER_ROW + 1
    for column, label in enumerate(IDENTITY, 1):
        _merge(sheet, top, column, bottom, column, label, font=head_font, fill=HEADER_FILL, align=CENTER_WRAP)
    for offset, day in enumerate(days):
        column = first_day + offset
        _put(sheet, top, column, day.day, font=head_font, fill=HEADER_FILL, align=CENTER, number_format='0')
        _put(sheet, bottom, column, WEEKDAY_LABELS[day.weekday()], font=head_font, fill=HEADER_FILL, align=CENTER)
    _merge(sheet, top, late_col, top, late_col + 1, 'Đi muộn', font=head_font, fill=HEADER_FILL, align=CENTER)
    _put(sheet, bottom, late_col, 'Lần', font=head_font, fill=HEADER_FILL, align=CENTER)
    _put(sheet, bottom, late_col + 1, 'Phút', font=head_font, fill=HEADER_FILL, align=CENTER)
    _merge(sheet, top, days_col, bottom, days_col, 'Số ngày', font=head_font, fill=HEADER_FILL, align=CENTER_WRAP)
    _merge(sheet, top, note_col, bottom, note_col, 'Ghi chú', font=head_font, fill=HEADER_FILL, align=CENTER_WRAP)
    sheet.row_dimensions[top].height = 20
    sheet.row_dimensions[bottom].height = 18

    # ---- body: department groups & 2 rows per employee
    row = bottom + 1
    serial = 0
    totals = {'people': 0, 'count': 0, 'minutes': 0, 'worked_days': 0}
    max_name_len = len('Tên nhân viên')
    max_job_len = len('Chức vụ')
    max_note_len = 24

    groups = [group for group in report.get('groups', []) if group.get('people')]
    for group in groups:
        for person in group['people']:
            name_text = person.get('name') or ''
            job_text = person.get('job') or ''
            note_text = person.get('note') or ''
            max_name_len = max(max_name_len, len(name_text))
            max_job_len = max(max_job_len, len(job_text))
            if note_text:
                max_note_len = max(max_note_len, *(len(line) for line in note_text.split('\n')))
    name_width = min(max(IDENTITY_WIDTHS[2], max_name_len + 3), 38)
    job_width = min(max(IDENTITY_WIDTHS[4], max_job_len + 3), 26)
    note_width = min(max(NOTE_WIDTH, max_note_len + 4), NOTE_MAX_WIDTH)

    if not groups:
        _merge(sheet, row, 1, row, last_col, 'Không có dữ liệu trong kỳ đã chọn',
               font=_font(italic=True, size=9), align=CENTER)
        sheet.row_dimensions[row].height = 24
        last_row = row
    else:
        body_font = _font(size=9)
        group_font = _font(True, size=9)
        for group in groups:
            _merge(sheet, row, 1, row, last_col, group['name'],
                   font=group_font, fill=GROUP_FILL, align=LEFT)
            sheet.row_dimensions[row].height = 19
            row += 1
            for group_serial, person in enumerate(group['people'], 1):
                serial += 1
                name_text = person.get('name') or ''
                job_text = person.get('job') or ''
                note_text = person.get('note') or ''

                identity_vals = (
                    group_serial,
                    person.get('code') or '',
                    name_text,
                    _machine_id_value(person.get('machine_code')),
                    job_text,
                )
                for column, value in enumerate(identity_vals, 1):
                    align = LEFT_WRAP if column == 3 else (CENTER_WRAP if column == 5 else CENTER)
                    _merge(sheet, row, column, row + 1, column, value, font=body_font, align=align)

                _put(sheet, row, len(IDENTITY), 'Vào', font=body_font, align=CENTER)
                _put(sheet, row + 1, len(IDENTITY), 'Ra', font=body_font, align=CENTER)

                cells = person.get('cells') or {}
                for offset, day in enumerate(days):
                    column = first_day + offset
                    cell = cells.get(day, {})
                    _put(sheet, row, column, format_clock(cell.get('in')), font=body_font, align=CENTER)
                    _put(sheet, row + 1, column, format_clock(cell.get('out')), font=body_font, align=CENTER)

                late = person.get('late') or {}
                late_count_cleared = bool(late.get('count_cleared'))
                late_min_cleared = bool(late.get('minutes_cleared'))
                worked_cleared = bool(person.get('worked_days_cleared'))
                late_count = None if late_count_cleared else max(0, round(late.get('count') or 0))
                late_minutes = None if late_min_cleared else max(0, round(late.get('minutes') or 0))
                raw_worked = person.get('worked_days')
                if worked_cleared:
                    worked_days = None
                else:
                    w_val = max(0.0, round(float(raw_worked or 0), 2))
                    worked_days = int(w_val) if w_val.is_integer() else w_val
                totals['people'] += 1
                totals['count'] += late_count or 0
                totals['minutes'] += late_minutes or 0
                totals['worked_days'] += worked_days or 0

                _merge(sheet, row, late_col, row + 1, late_col, late_count,
                       font=body_font, align=CENTER, number_format='0')
                _merge(sheet, row, late_col + 1, row + 1, late_col + 1, late_minutes,
                       font=body_font, align=CENTER, number_format='#,##0')
                worked_fmt = '0.##' if isinstance(worked_days, float) else '0'
                _merge(sheet, row, days_col, row + 1, days_col, worked_days,
                       font=body_font, align=CENTER, number_format=worked_fmt)
                _merge(sheet, row, note_col, row + 1, note_col, note_text,
                       font=body_font, align=LEFT_WRAP)

                row_h = _pair_row_height(name_text, job_text, note_text, name_width, job_width, note_width)
                sheet.row_dimensions[row].height = row_h
                sheet.row_dimensions[row + 1].height = row_h
                row += 2
        last_row = row - 1

    # ---- column widths, freeze panes, print setup
    widths = [IDENTITY_WIDTHS[0], IDENTITY_WIDTHS[1], name_width, IDENTITY_WIDTHS[3], job_width, IDENTITY_WIDTHS[5]]
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for offset in range(len(days)):
        sheet.column_dimensions[get_column_letter(first_day + offset)].width = DAY_WIDTH
    sheet.column_dimensions[get_column_letter(late_col)].width = LATE_COUNT_WIDTH
    sheet.column_dimensions[get_column_letter(late_col + 1)].width = LATE_MIN_WIDTH
    sheet.column_dimensions[get_column_letter(days_col)].width = WORKED_DAYS_WIDTH
    sheet.column_dimensions[get_column_letter(note_col)].width = note_width

    sheet.freeze_panes = f'{get_column_letter(first_day)}{bottom + 1}'
    pages_wide = max(1, ceil(len(days) / DAYS_PER_PAGE))
    print_area = f'A1:{get_column_letter(last_col)}{last_row}'
    _print_setup(sheet, f'{top}:{bottom}', f'A:{get_column_letter(len(IDENTITY))}', pages_wide, print_area)
    return totals


def build_attendance_book(report):
    """``report`` -> ``(.xlsx bytes, totals)``. Single sheet named ``Report``."""
    book = Workbook()
    sheet = book.active
    sheet.title = 'Report'
    totals = _report_sheet(sheet, report)
    book.properties.title = report.get('title') or 'BẢNG CÔNG THÁNG'
    book.properties.creator = 'TPD Holding'
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue(), totals
