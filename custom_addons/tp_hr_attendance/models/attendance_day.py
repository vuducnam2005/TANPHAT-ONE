"""Punches (sessions) and the shared day summary every employee may read."""
from datetime import date, datetime, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .attendance_common import (
    DATA_STATES,
    DEFAULT_TZ,
    HR_MANAGER,
    PROCESSOR_GROUPS,
    UNITS_STATES,
    can_manage,
    deny_direct,
    internal,
    local_to_utc,
    utc_to_local,
)
from .attendance_correction import float_clock

WEEKDAY_LABELS = ('T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN')


def _hours_overlap(start, end, window_start, window_end):
    return max(0.0, (min(end, window_end) - max(start, window_start)).total_seconds() / 3600)


def _clock(value):
    return utc_to_local(value).strftime('%H:%M') if value else ''


class AttendanceSession(models.Model):
    _name = 'tp.hr.attendance.session'
    _table = 'tp_phien_cham_cong'
    _description = 'Phiên vào - ra'
    _order = 'check_in desc'
    _check_company_auto = True

    employee_id = fields.Many2one('hr.employee', 'Nhân viên', required=True, index=True, check_company=True, ondelete='restrict')
    company_id = fields.Many2one('res.company', 'Công ty', required=True, index=True)
    work_date = fields.Date('Ngày công', required=True, index=True)
    check_in = fields.Datetime('Giờ vào', required=True)
    check_out = fields.Datetime('Giờ ra', required=True)
    worked_hours = fields.Float('Giờ ghi nhận', compute='_compute_worked_hours', store=True)
    # 'import' only labels legacy rows kept from before ATT-PRUNE-001; nothing creates it any more.
    source = fields.Selection([
        ('import', 'Dữ liệu cũ'),
        ('correction', 'Điều chỉnh đã duyệt'),
        ('enti', 'Đồng bộ máy chấm công'),
        ('device', 'Máy chấm công trực tiếp'),
    ], 'Nguồn', required=True, default='enti')
    # A punch replaced by an approved correction is kept inactive (never deleted) so the original stays auditable.
    active = fields.Boolean('Đang hiệu lực', default=True, index=True)
    day_id = fields.Many2one('tp.hr.attendance.day', 'Ngày công tổng hợp', index=True, ondelete='set null')
    correction_id = fields.Many2one('tp.hr.attendance.correction', 'Từ đề nghị', groups=PROCESSOR_GROUPS, readonly=True, ondelete='set null')
    superseded_by_id = fields.Many2one('tp.hr.attendance.correction', 'Được thay bởi đề nghị', groups=PROCESSOR_GROUPS, readonly=True,
                                       ondelete='set null')
    superseded_reason = fields.Char('Lý do thay nguồn', groups=PROCESSOR_GROUPS, readonly=True)

    _punch_unique = models.UniqueIndex('(employee_id, check_in, check_out)', 'Phiên vào-ra này đã được ghi nhận.')
    _order_valid = models.Constraint('CHECK(check_out > check_in)', 'Giờ ra phải sau giờ vào.')

    @api.depends('check_in', 'check_out')
    def _compute_worked_hours(self):
        for session in self:
            delta = (session.check_out - session.check_in) if session.check_in and session.check_out else timedelta()
            session.worked_hours = round(delta.total_seconds() / 3600, 2)

    @api.model_create_multi
    def create(self, vals_list):
        deny_direct(self)
        return super().create(vals_list)

    def write(self, vals):
        deny_direct(self)
        return super().write(vals)

    def unlink(self):
        deny_direct(self)
        return super().unlink()

    def export_data(self, fields_to_export):
        self.env['tp.hr.attendance.day']._tp_check_export(self, fields_to_export)
        return super().export_data(fields_to_export)


class AttendanceDay(models.Model):
    _name = 'tp.hr.attendance.day'
    _table = 'tp_cham_cong_ngay'
    _description = 'Ngày công'
    _order = 'work_date desc, employee_code, id'
    _check_company_auto = True

    employee_id = fields.Many2one('hr.employee', 'Nhân viên', required=True, index=True, check_company=True, ondelete='restrict')
    company_id = fields.Many2one('res.company', 'Công ty', required=True, index=True)
    work_date = fields.Date('Ngày công', required=True, index=True)
    weekday = fields.Char('Thứ', compute='_compute_labels')
    employee_code = fields.Char('Mã TP', readonly=True)
    employee_name = fields.Char('Tên nhân viên', readonly=True)
    department_id = fields.Many2one('hr.department', 'Phòng tại ngày công', readonly=True)
    first_in = fields.Datetime('Vào sớm nhất', readonly=True)
    last_out = fields.Datetime('Ra muộn nhất', readonly=True)
    in_time = fields.Char('Vào', readonly=True)
    out_time = fields.Char('Ra', readonly=True)
    session_count = fields.Integer('Số phiên', readonly=True)
    recorded_hours = fields.Float('Giờ ghi nhận', readonly=True, digits=(6, 2))
    scheduled_hours = fields.Float('Giờ theo lịch', readonly=True, digits=(6, 2))
    units = fields.Float('Số công', readonly=True, digits=(4, 2))
    units_state = fields.Selection(UNITS_STATES, 'Trạng thái công', readonly=True, default='unconfirmed', required=True)
    units_display = fields.Char('Công xác nhận', compute='_compute_labels')
    rule_id = fields.Many2one('tp.hr.attendance.rule', 'Quy tắc áp dụng', readonly=True)
    data_state = fields.Selection(DATA_STATES, 'Tình trạng dữ liệu', readonly=True, required=True, default='ok', index=True)
    # 'excel' (technical key kept) = a day summarized from its own sessions rather than projected from the sync.
    source_kind = fields.Selection([
        ('excel', 'Tổng hợp phiên vào-ra'),
        ('enti', 'Đồng bộ máy chấm công'),
        ('device', 'Máy chấm công trực tiếp'),
        ('correction', 'Điều chỉnh đã duyệt'),
    ], string='Nguồn chuẩn', default='excel', index=True)
    location_name = fields.Char('Địa điểm', readonly=True)
    location_override = fields.Boolean('Đã chỉnh địa điểm riêng', readonly=True, default=False)
    manual_note = fields.Char('Ghi chú thủ công', readonly=True)
    note_suppressed = fields.Boolean('Đã xóa ghi chú ngày', readonly=True, default=False)
    late_override_set = fields.Boolean('Đã chỉnh phút đi muộn ngày', readonly=True, default=False)
    late_override_minutes = fields.Integer('Phút đi muộn tùy chỉnh', readonly=True, default=0)
    source_updated_at = fields.Datetime('Cập nhật nguồn', readonly=True)
    version = fields.Integer('Phiên bản', readonly=True, default=1)
    session_ids = fields.One2many('tp.hr.attendance.session', 'day_id', 'Phiên vào-ra', readonly=True)

    _employee_day_unique = models.Constraint('UNIQUE(employee_id, work_date)', 'Mỗi nhân viên chỉ có một ngày công cho mỗi ngày.')

    @api.depends('work_date', 'units', 'units_state', 'employee_name')
    def _compute_labels(self):
        states = dict(UNITS_STATES)
        for day in self:
            day.weekday = WEEKDAY_LABELS[day.work_date.weekday()] if day.work_date else ''
            day.units_display = f'{day.units:.2f}'.replace('.', ',') if day.units_state == 'confirmed' else states.get(day.units_state, '')

    @api.depends('employee_name', 'work_date')
    def _compute_display_name(self):
        for day in self:
            day.display_name = f"{day.employee_name or ''} · {day.work_date.strftime('%d/%m/%Y') if day.work_date else ''}"

    @api.model_create_multi
    def create(self, vals_list):
        deny_direct(self)
        return super().create(vals_list)

    def write(self, vals):
        deny_direct(self)
        return super().write(vals)

    def unlink(self):
        deny_direct(self)
        return super().unlink()

    # ------------------------------------------------------------------ export
    @api.model
    def _tp_check_export(self, records, fields_to_export):
        records.check_access('read')
        user = self.env.user
        if user.has_group(HR_MANAGER):
            return True
        if records and all(can_manage(self.env, company) for company in records.company_id):
            return True
        own = self.env['hr.employee'].sudo().search([('user_id', '=', user.id)]).ids
        if own and all(record.sudo().employee_id.id in own for record in records):
            allowed = {
                'tp.hr.attendance.day': {
                    'work_date', 'weekday', 'employee_code', 'employee_name', 'first_in', 'last_out',
                    'in_time', 'out_time', 'session_count', 'recorded_hours', 'scheduled_hours',
                    'units', 'units_state', 'units_display', 'data_state', 'source_updated_at', 'version',
                },
                'tp.hr.attendance.session': {'work_date', 'check_in', 'check_out', 'worked_hours', 'source'},
            }.get(records._name, set())
            if any(field not in allowed for field in fields_to_export):
                raise AccessError(self.env._('Chỉ được xuất các cột công cá nhân công khai; không xuất trường liên kết hoặc dữ liệu riêng.'))
            return True
        raise AccessError(self.env._('Chỉ được xuất công của chính mình. Quản lý nhân sự xuất dữ liệu chung.'))

    def export_data(self, fields_to_export):
        self._tp_check_export(self, fields_to_export)
        return super().export_data(fields_to_export)

    # --------------------------------------------------------------- recompute
    @api.model
    def _tp_rule_for(self, company, work_date, department):
        rules = self.env['tp.hr.attendance.rule'].sudo().search([
            ('company_id', '=', company.id), ('state', '=', 'confirmed'), ('date_from', '<=', work_date),
            '|', ('date_to', '=', False), ('date_to', '>=', work_date)], order='date_from desc, id desc')
        rules = rules.filtered(lambda rule: rule.covers(work_date, department))
        # A department-specific rule wins over a company-wide one.
        return (rules.filtered('department_ids') or rules)[:1]

    @api.model
    def _tp_units(self, rule, work_date, sessions):
        if not rule._weekday_on(work_date):
            return 'off_schedule', 0.0, False
        base = datetime.combine(work_date, datetime.min.time())
        window = (base + timedelta(hours=rule.start_hour), base + timedelta(hours=rule.end_hour))
        pause = (base + timedelta(hours=rule.break_start), base + timedelta(hours=rule.break_end))
        scheduled = 0.0
        for session in sessions:
            start, end = utc_to_local(session.check_in), utc_to_local(session.check_out)
            scheduled += _hours_overlap(start, end, *window)
            if pause[1] > pause[0]:
                scheduled -= _hours_overlap(max(start, window[0]), min(end, window[1]), *pause) if end > window[0] and start < window[1] else 0.0
        scheduled = round(max(scheduled, 0.0), 2)
        return 'confirmed', scheduled, round(min(scheduled, rule.standard_hours) / rule.standard_hours, 2)

    @api.model
    def _tp_latest_approved_corrections(self, keys, company=None):
        """``{(employee_id, work_date): correction}`` of the latest applied correction per employee-day."""
        keys = set(keys)
        if not keys:
            return {}
        domain = [
            ('employee_id', 'in', list({employee_id for employee_id, _day in keys})),
            ('work_date', 'in', list({work_date for _employee, work_date in keys})),
            ('state', '=', 'approved'),
        ]
        if company:
            domain.append(('company_id', '=', company.id))
        latest = {}
        for correction in self.env['tp.hr.attendance.correction'].sudo().search(
                domain, order='reviewed_at desc, id desc'):
            key = (correction.employee_id.id, correction.work_date)
            if key in keys and key not in latest:
                latest[key] = correction
        return latest

    @api.model
    def _tp_open_corrections(self, keys, company=None):
        """``{(employee_id, work_date): correction}`` for the days whose latest applied correction set an in time only.

        Only an admin direct edit leaves the out empty (DEC-068); a ``clear_day`` deletion is NEVER an open
        in-only correction, and a later correction with both times takes over through active sessions.
        """
        latest = self._tp_latest_approved_corrections(keys, company=company)
        return {
            key: correction for key, correction in latest.items()
            if correction.operation_kind != 'clear_day' and not correction.requested_out
        }

    @api.model
    def _tp_cleared_corrections(self, keys, company=None):
        """``{(employee_id, work_date): correction}`` for days whose latest approved decision deleted the day's attendance."""
        latest = self._tp_latest_approved_corrections(keys, company=company)
        return {
            key: correction for key, correction in latest.items()
            if correction.operation_kind == 'clear_day'
        }

    @api.model
    def _tp_refresh(self, company, keys):
        """Create, update or drop day summaries for ``{(employee_id, work_date)}`` from their sessions."""
        if not keys:
            return self.browse()
        Session = self.env['tp.hr.attendance.session'].sudo()
        Day = internal(self)
        employees = self.env['hr.employee'].sudo().with_context(active_test=False).browse({emp for emp, _day in keys})
        latest = self._tp_latest_approved_corrections(keys, company=company)
        cleared = {k: c for k, c in latest.items() if c.operation_kind == 'clear_day'}
        opens = {k: c for k, c in latest.items() if c.operation_kind != 'clear_day' and not c.requested_out}
        touched = Day.browse()
        for employee_id, work_date in sorted(keys, key=lambda key: (key[1], key[0])):
            employee = employees.browse(employee_id)
            day = Day.search([('employee_id', '=', employee_id), ('work_date', '=', work_date)])
            if (employee_id, work_date) in cleared:
                if day:
                    day.unlink()
                continue
            sessions = Session.search([('employee_id', '=', employee_id), ('work_date', '=', work_date)], order='check_in')
            open_correction = opens.get((employee_id, work_date)) if not sessions else None
            if day and day.source_kind in ('enti', 'device') and not open_correction and not any(
                    session.source == 'correction' for session in sessions):
                # Only an approved correction may replace a synced day.
                continue
            if not sessions and not open_correction:
                if day and not (day.manual_note or '').strip() and not day.note_suppressed and not day.late_override_set:
                    day.unlink()
                continue
            if not day:
                day = Day.create({
                    'employee_id': employee_id, 'company_id': company.id, 'work_date': work_date,
                    'employee_code': employee.tp_employee_code, 'employee_name': employee.name,
                    'department_id': employee.department_id.id,
                })
            touched |= day
            internal(sessions.filtered(lambda session, day=day: session.day_id != day)).write({'day_id': day.id})
        touched._tp_recompute()
        return touched

    def _tp_recompute(self):
        now = fields.Datetime.now()
        day_keys = {(day.employee_id.id, day.work_date) for day in self}
        latest = self._tp_latest_approved_corrections(day_keys)
        cleared = {k: c for k, c in latest.items() if c.operation_kind == 'clear_day'}
        opens = {k: c for k, c in latest.items() if c.operation_kind != 'clear_day' and not c.requested_out}
        for day in internal(self):
            if (day.employee_id.id, day.work_date) in cleared:
                day.unlink()
                continue
            sessions = day.session_ids.sorted('check_in')
            open_correction = opens.get((day.employee_id.id, day.work_date)) if not sessions else None
            corrected = bool(open_correction) or any(session.source == 'correction' for session in sessions)
            if day.source_kind in ('enti', 'device') and not corrected:
                continue
            # An in set by the admin without an out is a half-punched day (today: still working).
            data_state = 'missing' if open_correction else 'ok'
            in_time, out_time = _clock(sessions[:1].check_in), _clock(sessions[-1:].check_out)
            first_in = sessions[:1].check_in or False
            if open_correction:
                first_in = local_to_utc(day.work_date, float_clock(open_correction.requested_in), DEFAULT_TZ)
                in_time, out_time = _clock(first_in), ''
            rule = self._tp_rule_for(day.company_id, day.work_date, day.department_id)
            units_state, scheduled, units = 'unconfirmed', 0.0, False
            if rule:
                units_state, scheduled, units = self._tp_units(rule, day.work_date, sessions)
                if data_state != 'ok' and units_state == 'confirmed':
                    units_state, units = 'pending', False
            vals = {
                'first_in': first_in, 'last_out': sessions[-1:].check_out or False,
                'in_time': in_time or False, 'out_time': out_time or False, 'session_count': len(sessions),
                'recorded_hours': round(sum(sessions.mapped('worked_hours')), 2), 'scheduled_hours': scheduled,
                'units': units or 0.0, 'units_state': units_state, 'rule_id': rule.id, 'data_state': data_state,
            }
            if corrected:
                vals['source_kind'] = 'correction'
            changed = {key: value for key, value in vals.items()
                       if (day[key].id if isinstance(day[key], models.BaseModel) else day[key]) != value
                       and not (isinstance(value, bool) and not value and not day[key])}
            if changed:
                changed.update(source_updated_at=now, version=day.version + 1 if day.source_updated_at else day.version)
                day.write(changed)
            elif not day.source_updated_at:
                day.write({'source_updated_at': now})

    # ------------------------------------------------------------------ board
    @api.model
    def _tp_parse_date(self, value):
        try:
            return date.fromisoformat(value) if value else None
        except (TypeError, ValueError):
            raise UserError(self.env._('Ngày không hợp lệ.')) from None
