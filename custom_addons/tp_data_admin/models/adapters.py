"""Per-model adapters for DATA-ADMIN-001.

Only models registered here can be trashed / restored / purged. The client can never pass an
arbitrary model to be sudo-deleted: unknown models (accounts, groups, ACL, delegation ledger,
passkeys/API keys, settings, the admin log itself …) are refused before any record is read.

Every adapter keeps its module's business semantics:
- display-only "hide" for history/log rows (never changes attendance, requests or results);
- the module's own action for effective data (``clear_day`` tombstone for a work day);
- archive (``active``) where it is the native meaning (calendar events, rooms, personal tasks);
- physical deletion only after an explicit dependency check, preserving effective sources first.

Guards of the source modules stay in force for everyone else. Where a guard would refuse even this
audited administrator flow, the adapter skips exactly that guard class with ``super(GuardClass, rec)``
after ``require_manage`` passed; it never patches ``BaseModel``.
"""
from odoo import fields
from odoo.exceptions import UserError

from odoo.addons.tp_hr_attendance.models.attendance_common import (
    DEFAULT_TZ,
    can as att_can,
    internal as att_internal,
    local_today,
)
from odoo.addons.tp_hr_attendance.models.attendance_compare import AttendanceResolution
from odoo.addons.tp_hr_attendance.models.attendance_config import AttendanceLog
from odoo.addons.tp_hr_attendance.models.attendance_correction import AttendanceCorrection, AttendanceEvidence
from odoo.addons.tp_hr_attendance.models.attendance_import import ADVISORY_KEY, AttendanceBatch
from odoo.addons.tp_hr_attendance.models.attendance_source_guard import AttendanceSourceAttachment
from odoo.addons.tp_request.models.request_common import (
    INTERNAL as REQ_INTERNAL,
    BRIDGE_INTERNAL,
    BRIDGE_KEY,
    internal as req_internal,
)
from odoo.addons.tp_request.models.request_history import TpRequestHistory

from .common import DATA_ADMIN, INCLUDE_TRASHED, data_admin, flag_sql

_REGISTRY = {}

# Never adaptable: identity, authority, secrets, technical metadata and the audit trail itself.
FORBIDDEN_MODELS = frozenset({
    'res.users', 'res.groups', 'res.partner', 'res.company', 'hr.employee', 'hr.version',
    'tp.admin.delegation', 'tp.admin.delegation.history', 'ir.access', 'ir.model', 'ir.model.fields',
    'ir.model.data', 'ir.ui.view', 'ir.ui.menu', 'ir.config_parameter', 'ir.attachment', 'ir.cron',
    'res.users.apikeys', 'auth.passkey.key', 'res.users.identitycheck', 'tp.data.admin.log',
})


def register(cls):
    _REGISTRY[cls.model] = cls
    return cls


def get_adapter_class(model_name):
    return _REGISTRY.get(model_name)


def adapter_catalog():
    return [(klass.model, klass.label, klass.module) for klass in _REGISTRY.values()]


def purge_requests(env, requests):
    """Hard-delete requests together with their approval steps and decisions, children first.

    ``tp.request.step.decision.request_id`` is a stored related many2one (ON DELETE SET NULL): deleting the
    request in one statement would update decisions whose step is being cascade-deleted (FK violation).
    """
    if not requests:
        return
    cascade = {'_tp_request_cascade_draft': REQ_INTERNAL}
    steps = env['tp.request.step'].sudo().with_context(active_test=False).search([('request_id', 'in', requests.ids)])
    if steps:
        steps.decision_ids.sudo().with_context(**cascade).unlink()
        steps.sudo().with_context(**cascade).unlink()
    req_internal(requests).unlink()


def evidence_of(env, model, ids):
    """Every attachment of the records, field attachments (``res_field`` set) included."""
    return env['ir.attachment'].sudo().search([
        ('res_model', '=', model), ('res_id', 'in', list(ids)),
        '|', ('res_field', '=', False), ('res_field', '!=', False)])


class BaseAdapter:
    model = ''
    label = ''
    module = ''
    mechanism = 'hide'
    flag_field = 'tp_trashed'
    can_trash = True
    can_restore = True
    can_purge = True
    can_note = False
    openable = True
    attendance_lock = False

    def __init__(self, env):
        self.env = env

    # ------------------------------------------------------------ identity
    def browse(self, ids):
        return self.env[self.model].sudo().with_context(active_test=False, **{INCLUDE_TRASHED: True}).browse(ids).exists()

    def company(self, rec):
        if 'company_id' in rec._fields and rec.company_id:
            return rec.company_id
        return self.env.company

    def code(self, rec):
        return ''

    def name(self, rec):
        return rec.display_name or ''

    def signature(self, rec):
        values = {'w': str(rec.write_date or ''), 'id': rec.id}
        if self.flag_field and self.flag_field in rec._fields:
            values['f'] = bool(rec[self.flag_field])
        if 'active' in rec._fields:
            values['a'] = bool(rec.active)
        return values

    def is_trashed(self, rec):
        if self.mechanism == 'archive':
            return not rec.active
        return bool(self.flag_field and rec[self.flag_field])

    # ------------------------------------------------------------ analysis
    def trash_blockers(self, rec):
        return []

    def restore_blockers(self, rec, entry):
        return []

    def purge_blockers(self, rec, options):
        return []

    def impacts(self, recs, operation, options):
        return []

    def lock(self, recs):
        if recs.ids:
            try:
                self.env.cr.execute(
                    f'SELECT id FROM "{recs._table}" WHERE id IN %s FOR UPDATE NOWAIT',  # noqa: S608
                    [tuple(recs.ids)],
                )
            except Exception as error:  # psycopg2 LockNotAvailable
                if getattr(error, 'pgcode', '') == '55P03':
                    raise UserError(self.env._(
                        'Có người khác đang thao tác trên %(kind)s này; vui lòng tải lại và thử lại sau.',
                        kind=self.label.lower()),
                    ) from error
                raise
        recs.invalidate_recordset()
        if self.attendance_lock:
            for company in {self.company(rec) for rec in recs}:
                self.env.cr.execute('SELECT pg_try_advisory_xact_lock(%s, %s)', [ADVISORY_KEY, company.id])
                if not self.env.cr.fetchone()[0]:
                    raise UserError(self.env._(
                        'Dữ liệu chấm công của %(company)s đang được đồng bộ ENTI / nhập / chốt kỳ; '
                        'thao tác bị khóa để tránh xung đột. Vui lòng thử lại sau ít phút.',
                        company=company.display_name,
                    ))

    # ------------------------------------------------------------ actions
    def do_trash(self, recs, reason):
        if self.mechanism == 'archive':
            recs.with_context(**self._quiet_ctx()).write({'active': False})
        else:
            flag_sql(self.env, self.model, self.flag_field, recs.ids, True)
        return {rec.id: {} for rec in recs}

    def do_restore(self, recs, entries):
        if self.mechanism == 'archive':
            recs.with_context(**self._quiet_ctx()).write({'active': True})
        else:
            flag_sql(self.env, self.model, self.flag_field, recs.ids, False)
        return {}

    def do_purge(self, recs, reason, options):
        recs.with_context(**self._quiet_ctx()).unlink()
        return {}

    def _quiet_ctx(self):
        return {
            'mail_notrack': True, 'tracking_disable': True, 'mail_create_nolog': True,
            'no_mail_to_attendees': True, 'dont_notify': True, 'mail_notify_force_send': False,
            'active_test': False,
        }


# ======================================================================== attendance
class _AttendanceAdapter(BaseAdapter):
    module = 'Chấm công'
    attendance_lock = True

    def _locked_period(self, company, day):
        if not day:
            return self.env['tp.hr.attendance.period']
        return self.env['tp.hr.attendance.period'].sudo().search([
            ('company_id', '=', company.id), ('state', '=', 'locked'),
            ('date_from', '<=', day), ('date_to', '>=', day),
        ], limit=1)

    def _require_lock_right(self, company, day):
        period = self._locked_period(company, day)
        if period and not att_can(self.env, 'lock', company):
            raise UserError(self.env._('Ngày %(day)s thuộc kỳ đã chốt %(period)s; cần quyền chốt kỳ để can thiệp.',
                                       day=day.strftime('%d/%m/%Y'), period=period.name))
        return period


def effect_fingerprint(env, company, employee, day):
    """What the attendance screens show for one employee-day (cell + summary + live sessions)."""
    Day = env['tp.hr.attendance.day'].sudo()
    today = local_today(DEFAULT_TZ)
    cell = {}
    if day <= today:
        cells, _leave = Day._tp_presence(company, [employee.id], day, day, today)
        cell = cells.get((employee.id, day)) or {}
    row = Day.search([('employee_id', '=', employee.id), ('work_date', '=', day)], limit=1)
    sessions = env['tp.hr.attendance.session'].sudo().search([
        ('employee_id', '=', employee.id), ('work_date', '=', day), ('active', '=', True),
    ], order='check_in, id')
    return {
        'state': cell.get('state') or '', 'in': cell.get('in') or '', 'out': cell.get('out') or '',
        'cleared': bool(cell.get('cleared')), 'source': cell.get('source') or '',
        'day_in': row.in_time or '', 'day_out': row.out_time or '', 'units': row.units,
        'hours': row.recorded_hours, 'data_state': row.data_state or '', 'units_state': row.units_state or '',
        'sessions': [(str(s.check_in), str(s.check_out), s.source) for s in sessions],
    }


def latest_approved(env, company, employee, day, exclude=None):
    domain = [
        ('company_id', '=', company.id), ('employee_id', '=', employee.id),
        ('work_date', '=', day), ('state', '=', 'approved'),
    ]
    if exclude:
        domain.append(('id', 'not in', exclude.ids))
    return env['tp.hr.attendance.correction'].sudo().search(domain, order='reviewed_at desc, id desc', limit=1)


@register
class CorrectionAdapter(_AttendanceAdapter):
    """Lịch sử chỉnh sửa công: đề nghị điều chỉnh, sửa trực tiếp, phiếu xóa công, phiếu đã xử lý."""
    model = 'tp.hr.attendance.correction'
    label = 'Lịch sử chỉnh sửa công / phiếu điều chỉnh'
    flag_field = 'tp_history_hidden'
    can_note = True

    def code(self, rec):
        return rec.name or ''

    def name(self, rec):
        kind = dict(rec._fields['operation_kind'].selection).get(rec.operation_kind, '')
        state = dict(rec._fields['state'].selection).get(rec.state, '')
        day = rec.work_date.strftime('%d/%m/%Y') if rec.work_date else ''
        return f'{rec.employee_name or ""} · {day} · {kind} · {state}'

    def signature(self, rec):
        values = super().signature(rec)
        values.update(state=rec.state, version=rec.version)
        return values

    def trash_blockers(self, rec):
        if rec.state == 'submitted':
            return [self.env._('%(name)s đang chờ duyệt: duyệt, trả lại hoặc để người gửi thu hồi trước khi xóa.', name=rec.name)]
        return []

    def purge_blockers(self, rec, options):
        blockers = self.trash_blockers(rec)
        if rec.state == 'approved':
            try:
                self._require_lock_right(rec.company_id, rec.work_date)
            except UserError as error:
                blockers.append(str(error.args[0]))
        return blockers

    def impacts(self, recs, operation, options):
        out = []
        approved = recs.filtered(lambda r: r.state == 'approved')
        projections = recs.mapped('tp_request_id')
        if operation in ('trash', 'restore'):
            out.append(self.env._(
                'Chỉ ẩn/hiện dòng lịch sử. Giờ công, số công, cờ chống ENTI khôi phục và kỳ đã chốt KHÔNG thay đổi.'))
            if projections:
                out.append(self.env._('Kèm ẩn/hiện %(n)s bản chiếu trong "Yêu cầu phê duyệt": %(codes)s.',
                                      n=len(projections), codes=', '.join(projections.mapped('code'))))
        if operation == 'purge':
            if approved:
                out.append(self.env._(
                    '%(n)s phiếu đang là nguồn hiệu lực (đã duyệt): hệ thống tạo phiếu "Bảo toàn hiệu lực" giữ nguyên giờ công, '
                    'cờ ghi đè chống ENTI, thứ tự quyết định và phiên vào-ra trước khi xóa; kết quả công được đối chiếu trước/sau '
                    'và hủy toàn bộ nếu lệch.', n=len(approved)))
            others = recs - approved
            if others:
                out.append(self.env._('%(n)s phiếu không còn hiệu lực (từ chối/trả lại/thu hồi/vô hiệu lực/nháp): xóa không đổi công.',
                                      n=len(others)))
            if projections:
                out.append(self.env._('Xóa kèm %(n)s bản chiếu đơn tương ứng (1-1) trong "Yêu cầu phê duyệt": %(codes)s.',
                                      n=len(projections), codes=', '.join(projections.mapped('code'))))
            evidence = len(evidence_of(self.env, self.model, recs.ids))
            if evidence:
                out.append(self.env._('Xóa %(n)s tệp minh chứng gắn với phiếu (nội dung tệp chỉ bị dọn khi không còn bản ghi nào dùng chung).',
                                      n=evidence))
        return out

    def _push_correction_bus(self, recs, event_type):
        if 'bus.bus' not in self.env or not recs:
            return
        bus = self.env['bus.bus'].sudo()
        for rec in recs.sudo():
            targets = (rec.reviewer_user_ids | rec.employee_id.user_id | self.env.user).filtered(
                lambda u: u.active and not u.share and rec.company_id in u.company_ids,
            )
            for u in targets:
                bus._sendone(u, 'tp_request/updated', {
                    'event': event_type,
                    'correction_id': rec.id,
                    'company_id': rec.company_id.id,
                })

    def do_trash(self, recs, reason):
        flag_sql(self.env, self.model, self.flag_field, recs.ids, True)
        detail = {}
        for rec in recs:
            projection = rec.tp_request_id
            if projection:
                flag_sql(self.env, 'tp.request', 'tp_trashed', projection.ids, True)
            detail[rec.id] = {'detail': {'projection_request_ids': projection.ids}}
        self._push_correction_bus(recs, 'trashed')
        return detail

    def do_restore(self, recs, entries):
        flag_sql(self.env, self.model, self.flag_field, recs.ids, False)
        ids = set(recs.tp_request_id.ids)
        for entry in entries:
            ids.update((entry.detail or {}).get('projection_request_ids') or [])
        existing = self.env['tp.request'].sudo().with_context(**{INCLUDE_TRASHED: True}).browse(sorted(ids)).exists()
        # Only the 1-1 projections of these corrections, never an unrelated request.
        existing = existing.filtered(lambda r: r.attendance_correction_id in recs)
        flag_sql(self.env, 'tp.request', 'tp_trashed', existing.ids, False)
        self._push_correction_bus(recs, 'restored')
        return {}

    def do_purge(self, recs, reason, options):
        preserved = {}
        Correction = self.env['tp.hr.attendance.correction']
        for rec in recs.sorted('id'):
            company, employee, day = rec.company_id, rec.employee_id, rec.work_date
            before = None
            if day:
                self.env['tp.hr.attendance.day'].sudo()._tp_refresh(company, {(employee.id, day)}, allow_locked=True)
                before = effect_fingerprint(self.env, company, employee, day)
            carrier = Correction
            if rec.state == 'approved':
                period = self._require_lock_right(company, day)
                carrier = self._preserve(rec, reason, period)
                preserved[rec.id] = carrier.name
            projection = rec.tp_request_id
            evidence = evidence_of(self.env, self.model, rec.ids)
            if evidence:
                super(AttendanceEvidence, evidence).unlink()
            purge_requests(self.env, projection)
            # Skip only the owner/draft guard of the source module (and its bridge, handled just above).
            super(AttendanceCorrection, att_internal(rec)).unlink()
            if day:
                self.env['tp.hr.attendance.day'].sudo()._tp_refresh(company, {(employee.id, day)}, allow_locked=True)
                after = effect_fingerprint(self.env, company, employee, day)
                if before != after:
                    raise UserError(self.env._(
                        'Không xóa vĩnh viễn %(name)s: kết quả công ngày %(day)s của %(emp)s sẽ thay đổi '
                        '(trước %(before)s, sau %(after)s). Đã hủy toàn bộ thao tác; dùng "Hoàn tác công" hoặc "Sửa chấm công" '
                        'nếu muốn đổi công.', name=rec.name, day=day.strftime('%d/%m/%Y'), emp=employee.name,
                        before=f"{before['in']}-{before['out']} {before['state']}",
                        after=f"{after['in']}-{after['out']} {after['state']}"))
            if carrier:
                # A pending "undo day deletion" in the trash now follows the carrier tombstone.
                day_entries = self.env['tp.data.trash'].sudo().search([
                    ('res_model', '=', 'tp.hr.attendance.day'), ('state', '=', 'trashed'), ('res_id', '=', rec.id)])
                for entry in day_entries:
                    detail = dict(entry.detail or {}, tombstone_id=carrier.id, tombstone_name=carrier.name)
                    data_admin(entry).write({'res_id': carrier.id, 'detail': detail})
        return preserved

    def _preserve(self, rec, reason, period):
        """Create the canonical carrier that takes over ``rec``'s effect before ``rec`` is deleted."""
        Correction = att_internal(self.env['tp.hr.attendance.correction']).with_context(**{BRIDGE_KEY: BRIDGE_INTERNAL})
        source = rec.sudo()
        orig = source.reviewer_id.name or source.create_uid.name or ''
        acted = fields.Datetime.to_string(source.reviewed_at) if source.reviewed_at else ''
        carrier = Correction.create({
            'employee_id': source.employee_id.id,
            'company_id': source.company_id.id,
            'department_id': source.department_id.id,
            'employee_code': source.employee_code,
            'employee_name': source.employee_name,
            'work_date': source.work_date,
            'operation_kind': source.operation_kind,
            'supplement_kind': source.supplement_kind,
            'requested_in': source.requested_in,
            'requested_out': source.requested_out,
            'location': source.location,
            'reason': self.env._('Bảo toàn hiệu lực của %(name)s khi xóa vĩnh viễn: %(reason)s', name=source.name, reason=reason),
            'admin_edit': True,
            'state': 'approved',
            # The real intervener; the original decision time keeps the decision order unchanged.
            'reviewer_id': self.env.uid,
            'reviewed_at': source.reviewed_at or fields.Datetime.now(),
            'review_note': self.env._('Tiếp nhận hiệu lực của %(name)s (người quyết định gốc: %(orig)s lúc %(at)s UTC).',
                                      name=source.name, orig=orig, at=acted),
            'current_in': source.current_in,
            'current_out': source.current_out,
            'replaced_times': source.replaced_times,
            'replaced_location': source.replaced_location,
            'before_snapshot': source.before_snapshot,
            'after_snapshot': source.after_snapshot,
            'source_ref': f'preserve:{source.name}',
            'is_amendment': source.is_amendment,
            'period_id': source.period_id.id,
            'day_id': source.day_id.id,
            'session_id': source.session_id.id,
            'tp_history_hidden': source.tp_history_hidden,
        })
        Session = att_internal(self.env['tp.hr.attendance.session']).with_context(active_test=False)
        Session.search([('correction_id', '=', source.id)]).write({'correction_id': carrier.id})
        Session.search([('superseded_by_id', '=', source.id)]).write({'superseded_by_id': carrier.id})
        self.env['tp.hr.attendance.log']._tp_log(carrier, 'correction_preserve', {
            'request': carrier.name, 'preserves': source.name, 'reason': reason,
            'employee_id': source.employee_id.id, 'work_date': source.work_date,
            'period': period.name if period else '',
        })
        return carrier

    def apply_note(self, recs, note):
        now = fields.Datetime.now()
        for rec in recs:
            att_internal(rec).with_context(**{BRIDGE_KEY: BRIDGE_INTERNAL}).write({
                'tp_admin_note': note or False, 'tp_admin_note_by_id': self.env.uid, 'tp_admin_note_at': now,
            })
            self.env['tp.hr.attendance.log']._tp_log(rec, 'correction_admin_note', {'request': rec.name, 'note': note})


@register
class AttendanceDayAdapter(_AttendanceAdapter):
    """Công ngày: xóa bằng phiếu xóa công chuẩn (DEC-078); hoàn tác là thao tác riêng."""
    model = 'tp.hr.attendance.day'
    label = 'Công ngày'
    mechanism = 'clear_day'
    flag_field = None
    can_purge = False
    openable = False

    def code(self, rec):
        return rec.employee_code or ''

    def name(self, rec):
        return f"{rec.employee_name or ''} · {rec.work_date.strftime('%d/%m/%Y') if rec.work_date else ''}"

    def is_trashed(self, rec):
        return False

    def trash_blockers(self, rec):
        Corr = self.env['tp.hr.attendance.correction'].sudo()
        snap = Corr._tp_day_state_snapshot(rec.company_id, rec.employee_id, rec.work_date)
        out = []
        if snap['pending']:
            out.append(self.env._('%(day)s: đang có đề nghị %(name)s chờ duyệt; xử lý phiếu đó trước.',
                                  day=self.name(rec), name=snap['pending'].name))
        if snap['is_cleared']:
            out.append(self.env._('%(day)s: công đã được xóa trước đó.', day=self.name(rec)))
        elif not snap['has_deletable_data']:
            out.append(self.env._('%(day)s: không có dữ liệu chấm công để xóa.', day=self.name(rec)))
        if snap['period'] and not att_can(self.env, 'lock', rec.company_id):
            out.append(self.env._('%(day)s thuộc kỳ đã chốt %(period)s; cần quyền chốt kỳ.', day=self.name(rec),
                                  period=snap['period'].name))
        return out

    def purge_blockers(self, rec, options):
        return [self.env._('Công ngày là bảng tổng hợp; không xóa vĩnh viễn. Dùng "Xóa (đưa vào thùng rác)" '
                           '(phiếu xóa công chống ENTI khôi phục) hoặc "Sửa chấm công" để đổi nguồn.')]

    def impacts(self, recs, operation, options):
        if operation == 'trash':
            return [self.env._(
                'Dùng thao tác "Xóa công ngày" chuẩn: phiên vào-ra cũ chuyển không hiệu lực, dữ liệu ENTI gốc giữ làm bằng chứng '
                'nhưng KHÔNG được đồng bộ ENTI / nhập Excel tạo lại; ngày trong kỳ đã chốt ghi đính chính. Có thể '
                '"Hoàn tác xóa công" từ Thùng rác khi chưa có thao tác mới hơn.')]
        return []

    def do_trash(self, recs, reason):
        result = {}
        # Snapshot first: deleting the day refreshes (and removes) the summary rows of the batch.
        targets = [(rec.id, rec.company_id, rec.employee_id.id, rec.work_date.isoformat()) for rec in recs]
        for rec_id, company, employee_id, work_date in targets:
            Corr = self.env['tp.hr.attendance.correction'].with_company(company).with_context(
                _tp_data_admin_skip_entry=DATA_ADMIN)
            res = Corr.tp_admin_delete_day(employee_id, work_date, reason)
            result[rec_id] = {
                'res_id': res['id'],
                'detail': {'tombstone_id': res['id'], 'tombstone_name': res['name'], 'day_id': rec_id,
                           'employee_id': employee_id, 'work_date': work_date},
            }
        return result

    # ---- restore = "Hoàn tác xóa công" (entries are keyed by the tombstone id)
    def tombstone(self, entry):
        tomb_id = (entry.detail or {}).get('tombstone_id') or entry.res_id
        return self.env['tp.hr.attendance.correction'].sudo().browse(tomb_id).exists()

    def restore_blockers(self, rec, entry):
        tomb = self.tombstone(entry)
        if not tomb or tomb.state != 'approved' or tomb.operation_kind != 'clear_day':
            return [self.env._('Không còn phiếu xóa công hiệu lực cho %(name)s; không hoàn tác được.', name=entry.res_name)]
        out = []
        newest = latest_approved(self.env, tomb.company_id, tomb.employee_id, tomb.work_date)
        if newest != tomb:
            out.append(self.env._('%(name)s: sau khi xóa đã có quyết định mới hơn (%(newer)s); không hoàn tác để tránh ghi đè.',
                                  name=entry.res_name, newer=newest.name))
        pending = self.env['tp.hr.attendance.correction'].sudo().search([
            ('employee_id', '=', tomb.employee_id.id), ('work_date', '=', tomb.work_date), ('state', '=', 'submitted')], limit=1)
        if pending:
            out.append(self.env._('%(name)s: đang có đề nghị %(p)s chờ duyệt.', name=entry.res_name, p=pending.name))
        period = self._locked_period(tomb.company_id, tomb.work_date)
        if period and not att_can(self.env, 'lock', tomb.company_id):
            out.append(self.env._('%(name)s thuộc kỳ đã chốt %(period)s; cần quyền chốt kỳ.', name=entry.res_name, period=period.name))
        return out

    def restore_impacts(self, entries):
        return [self.env._(
            'Hoàn tác xóa công: phiếu xóa công chuyển "Đã vô hiệu lực" (giữ lịch sử), phiên vào-ra bị thay khi xóa được kích hoạt lại, '
            'ENTI được chiếu lại theo quy tắc chuẩn (vẫn tôn trọng điều chỉnh đã duyệt và kỳ đã chốt). Dòng nhập Excel đã đóng không tự mở lại.')]

    def undo(self, entry, reason):
        tomb = self.tombstone(entry)
        company, employee, day = tomb.company_id, tomb.employee_id, tomb.work_date
        period = self._require_lock_right(company, day)
        Session = att_internal(self.env['tp.hr.attendance.session']).with_context(active_test=False)
        revived = Session.search([('superseded_by_id', '=', tomb.id), ('active', '=', False)])
        now = fields.Datetime.now()
        att_internal(tomb).with_context(**{BRIDGE_KEY: BRIDGE_INTERNAL}).write({
            'state': 'invalidated', 'invalidated_by_id': self.env.uid, 'invalidated_at': now,
            'invalidate_reason': reason, 'version': tomb.version + 1,
        })
        if revived:
            revived.write({'active': True, 'superseded_by_id': False, 'superseded_reason': False})
        enti_days = self.env['tp.hr.attendance.enti.day'].sudo().search([
            ('company_id', '=', company.id), ('employee_id', '=', employee.id), ('work_date', '=', day),
            ('state', '=', 'superseded_correction')])
        for enti in enti_days:
            enti._tp_project_to_canonical()
        self.env['tp.hr.attendance.day'].sudo()._tp_refresh(company, {(employee.id, day)}, allow_locked=bool(period))
        if period:
            att_internal(period).write({'version': period.version + 1})
            self.env['tp.hr.attendance.log']._tp_log(period, 'period_amend', {
                'request': tomb.name, 'operation_kind': 'undo_clear_day', 'employee_id': employee.id,
                'work_date': day, 'version': period.version, 'reason': reason,
            })
        tomb._tp_log('correction_admin_undo_delete', reason=reason, sessions_revived=len(revived),
                     enti_reprojected=len(enti_days), amendment=bool(period))
        tomb._tp_notify_bus('approve')
        return {'tombstone': tomb.name, 'sessions_revived': len(revived), 'enti_reprojected': len(enti_days)}


class _HiddenLogAdapter(_AttendanceAdapter):
    guard_class = None

    def do_purge(self, recs, reason, options):
        super(self.guard_class, att_internal(recs)).unlink()
        return {}


@register
class AttendanceLogAdapter(_HiddenLogAdapter):
    model = 'tp.hr.attendance.log'
    label = 'Nhật ký chấm công'
    guard_class = AttendanceLog
    attendance_lock = False

    def code(self, rec):
        return rec.action or ''

    def name(self, rec):
        return f'{rec.model or ""} #{rec.res_id} · {rec.action or ""} · {rec.create_date or ""}'

    def impacts(self, recs, operation, options):
        return [self.env._('Nhật ký thuần: ẩn/xóa không đổi giờ công, số công hay kỳ công. Thao tác này vẫn được ghi vào '
                           '"Nhật ký quản trị dữ liệu" (không xóa được).')]


@register
class ResolutionAdapter(_HiddenLogAdapter):
    model = 'tp.hr.attendance.resolution'
    label = 'Nhật ký chọn nguồn đối chiếu'
    guard_class = AttendanceResolution

    def name(self, rec):
        day = rec.work_date.strftime('%d/%m/%Y') if rec.work_date else ''
        return f'{rec.employee_id.name or ""} · {day} · {rec.decision or ""}'

    def trash_blockers(self, rec):
        if rec.is_latest:
            return [self.env._('%(name)s là quyết định chọn nguồn đang hiệu lực; chọn lại nguồn trong "Bảng dữ liệu theo file" '
                               'trước, chỉ quyết định đã bị thay mới được xóa.', name=self.name(rec))]
        return []

    def purge_blockers(self, rec, options):
        return self.trash_blockers(rec)

    def impacts(self, recs, operation, options):
        return [self.env._('Chỉ quyết định đã bị thay (không còn hiệu lực) được ẩn/xóa; kết quả đối chiếu hiện hành không đổi.')]


@register
class BatchAdapter(_AttendanceAdapter):
    model = 'tp.hr.attendance.batch'
    label = 'Lịch sử nhập Excel chấm công'

    def code(self, rec):
        return rec.batch_code or ''

    def name(self, rec):
        return f'{rec.name or ""} · {rec.file_name or ""}'

    def _dependencies(self, rec):
        Session = self.env['tp.hr.attendance.session'].sudo().with_context(active_test=False)
        sessions = Session.search_count(['|', ('batch_id', '=', rec.id), ('source_batch_ids', 'in', rec.id)])
        resolutions = self.env['tp.hr.attendance.resolution'].sudo().with_context(**{INCLUDE_TRASHED: True}).search_count(
            ['|', ('batch_a_id', '=', rec.id), ('batch_b_id', '=', rec.id)])
        return sessions, resolutions

    def purge_blockers(self, rec, options):
        sessions, resolutions = self._dependencies(rec)
        out = []
        if sessions:
            out.append(self.env._('%(code)s là nguồn của %(n)s phiên vào-ra (kể cả phiên đã bị thay): giữ lô làm bằng chứng; '
                                  'chỉ đưa vào thùng rác (ẩn).', code=rec.batch_code, n=sessions))
        if resolutions:
            out.append(self.env._('%(code)s đang được %(n)s quyết định chọn nguồn đối chiếu tham chiếu; xử lý các quyết định đó trước.',
                                  code=rec.batch_code, n=resolutions))
        return out

    def impacts(self, recs, operation, options):
        if operation in ('trash', 'restore'):
            return [self.env._('Chỉ ẩn/hiện lô trong "Lịch sử nhập Excel"; phiên công, độ phủ nguồn và kết quả công không đổi.')]
        lines = self.env['tp.hr.attendance.line'].sudo().search_count([('batch_id', 'in', recs.ids)])
        return [self.env._('Xóa lô cùng %(n)s dòng nhập và ảnh chụp tệp của chính lô (không phiên công nào dùng lô).', n=lines)]

    def do_purge(self, recs, reason, options):
        files = self.env['ir.attachment'].sudo().search([('res_model', '=', self.model), ('res_id', 'in', recs.ids)])
        if files:
            super(AttendanceSourceAttachment, files).unlink()
        super(AttendanceBatch, att_internal(recs)).unlink()
        return {}


# ======================================================================== requests
@register
class RequestHistoryAdapter(BaseAdapter):
    model = 'tp.request.history'
    label = 'Lịch sử phê duyệt đơn'
    module = 'Yêu cầu phê duyệt'

    def code(self, rec):
        return rec.request_id.code or ''

    def name(self, rec):
        action = dict(rec._fields['action'].selection).get(rec.action, rec.action or '')
        return f'{rec.actor_name or ""} · {action} · {rec.created_at or ""}'

    def impacts(self, recs, operation, options):
        return [self.env._('Chỉ ẩn/xóa dòng lịch sử; trạng thái, bước duyệt và hiệu lực của đơn không đổi '
                           '(thống kê thời gian xử lý có thể không tính dòng đã xóa).')]

    def do_purge(self, recs, reason, options):
        super(TpRequestHistory, recs.sudo()).unlink()
        return {}


@register
class RequestAdapter(BaseAdapter):
    model = 'tp.request'
    label = 'Đơn yêu cầu phê duyệt'
    module = 'Yêu cầu phê duyệt'
    TRASHABLE = ('draft', 'returned', 'withdrawn', 'rejected', 'invalidated')

    def code(self, rec):
        return rec.code or ''

    def name(self, rec):
        return f'{rec.title or ""} · {rec.requester_name_snap or rec.requester_user_id.name or ""}'

    def signature(self, rec):
        values = super().signature(rec)
        values.update(state=rec.approval_state, version=rec.version)
        return values

    def trash_blockers(self, rec):
        out = []
        if rec.attendance_correction_id:
            out.append(self.env._('%(code)s là bản chiếu của phiếu công %(corr)s; thao tác trên "Lịch sử chỉnh sửa công" '
                                  'để giữ đồng bộ 1-1.', code=rec.code, corr=rec.attendance_correction_id.name))
        if rec.approval_state not in self.TRASHABLE:
            state = dict(rec._fields['approval_state'].selection).get(rec.approval_state)
            out.append(self.env._('%(code)s đang "%(state)s": xử lý hiệu lực trước (rút / từ chối / vô hiệu lực đơn trong '
                                  '"Yêu cầu phê duyệt"), sau đó mới xóa.', code=rec.code, state=state))
        return out

    def purge_blockers(self, rec, options):
        return self.trash_blockers(rec)

    def impacts(self, recs, operation, options):
        out = [self.env._('Chỉ đơn không còn hiệu lực (nháp, trả lại, đã rút, từ chối, vô hiệu lực) được xóa; '
                          'nghỉ phép / đi muộn / thiết bị đã duyệt không bị ảnh hưởng.')]
        if operation == 'purge':
            out.append(self.env._('Xóa vĩnh viễn kèm bước duyệt, quyết định, lịch sử và tệp đính kèm của chính đơn.'))
        return out

    def _push_request_bus(self, recs, event_type):
        if 'bus.bus' not in self.env or not recs:
            return
        bus = self.env['bus.bus'].sudo()
        for rec in recs.sudo():
            targets = (rec.current_approver_ids | rec.requester_user_id | self.env.user).filtered(
                lambda u: u.active and not u.share and rec.company_id in u.company_ids,
            )
            for u in targets:
                bus._sendone(u, 'tp_request/updated', {
                    'event': event_type,
                    'request_id': rec.id,
                    'company_id': rec.company_id.id,
                })

    def do_trash(self, recs, reason):
        out = super().do_trash(recs, reason)
        self._push_request_bus(recs, 'trashed')
        return out

    def do_restore(self, recs, entries):
        out = super().do_restore(recs, entries)
        self._push_request_bus(recs, 'restored')
        return out

    def do_purge(self, recs, reason, options):
        self._push_request_bus(recs, 'purged')
        purge_requests(self.env, recs)
        return {}


# ======================================================================== calendar / rooms / tasks
@register
class CalendarEventAdapter(BaseAdapter):
    model = 'calendar.event'
    label = 'Lịch làm việc / đặt phòng'
    module = 'Lịch làm việc'
    mechanism = 'archive'
    flag_field = None

    def company(self, rec):
        return rec.user_id.company_id or self.env.company

    def name(self, rec):
        return f'{rec.name or ""} · {rec.start or ""}'

    def trash_blockers(self, rec):
        if rec.recurrency or rec.recurrence_id:
            return [self.env._('"%(name)s" là lịch lặp lại; xử lý cả chuỗi trong Lịch làm việc.', name=rec.name)]
        return []

    def purge_blockers(self, rec, options):
        return self.trash_blockers(rec)

    def impacts(self, recs, operation, options):
        booked = recs.filtered(lambda e: e.tp_room_id and e.tp_room_booking_state == 'confirmed')
        if operation == 'trash':
            out = [self.env._('Lịch được lưu trữ (ẩn với người tham dự); không gửi thư hủy tự động.')]
            if booked:
                out.append(self.env._('Giải phóng %(n)s lượt đặt phòng họp đã xác nhận.', n=len(booked)))
            return out
        if operation == 'restore':
            return [self.env._('Khôi phục lịch nhưng KHÔNG tự đặt lại phòng và KHÔNG gửi lại lời mời; đặt lại phòng nếu cần.')]
        return [self.env._('Xóa vĩnh viễn lịch cùng danh sách người tham dự; không gửi thông báo.')]


@register
class MeetingRoomAdapter(BaseAdapter):
    model = 'tp.meeting.room'
    label = 'Danh mục phòng họp'
    module = 'Lịch làm việc'
    mechanism = 'archive'
    flag_field = None

    def code(self, rec):
        return rec.code or ''

    def name(self, rec):
        return rec.name or ''

    def _events(self, rec):
        return self.env['calendar.event'].sudo().with_context(active_test=False).search([('tp_room_id', '=', rec.id)])

    def trash_blockers(self, rec):
        upcoming = self._events(rec).filtered(
            lambda e: e.active and e.tp_room_booking_state == 'confirmed' and e.stop and e.stop >= fields.Datetime.now())
        if upcoming:
            return [self.env._('Phòng %(code)s còn %(n)s lượt đặt sắp tới (%(names)s); chuyển hoặc hủy đặt phòng trước.',
                               code=rec.code, n=len(upcoming), names=', '.join(upcoming[:5].mapped('name')))]
        return []

    def purge_blockers(self, rec, options):
        events = self._events(rec)
        target = options.get('target_room')
        out = []
        if events and not target:
            out.append(self.env._('Phòng %(code)s đang được %(n)s lịch tham chiếu; chọn "Phòng thay thế" để chuyển liên kết '
                                  'trước khi xóa vĩnh viễn, hoặc chỉ lưu trữ.', code=rec.code, n=len(events)))
        if target and (target == rec or not target.active or target.company_id != rec.company_id):
            out.append(self.env._('Phòng thay thế phải đang hoạt động, cùng công ty và khác phòng bị xóa.'))
        return out

    def impacts(self, recs, operation, options):
        if operation == 'purge':
            n = sum(len(self._events(rec)) for rec in recs)
            target = options.get('target_room')
            if n and target:
                return [self.env._('Chuyển %(n)s lịch sang phòng %(t)s (kiểm tra trùng giờ) rồi xóa vĩnh viễn danh mục.',
                                   n=n, t=target.display_name)]
            return [self.env._('Xóa vĩnh viễn danh mục phòng (không còn lịch tham chiếu).')]
        return [self.env._('Lưu trữ / khôi phục danh mục; lịch cũ vẫn giữ tên phòng.')]

    def do_purge(self, recs, reason, options):
        target = options.get('target_room')
        for rec in recs:
            events = self._events(rec)
            if events and target:
                events.with_context(**self._quiet_ctx()).write({'tp_room_id': target.id})
        recs.unlink()
        return {}


@register
class PersonalTaskAdapter(BaseAdapter):
    model = 'project.task'
    label = 'Việc cá nhân'
    module = 'Việc cá nhân'
    mechanism = 'archive'
    flag_field = None

    def company(self, rec):
        return rec.company_id or self.env.company

    def trash_blockers(self, rec):
        if rec.project_id:
            return [self.env._('"%(name)s" là việc của dự án/kế hoạch (chưa phát hành trong phạm vi này); chỉ việc cá nhân được xóa ở đây.',
                               name=rec.name)]
        return []

    def purge_blockers(self, rec, options):
        out = self.trash_blockers(rec)
        children = rec.with_context(active_test=False).child_ids
        if children:
            out.append(self.env._('"%(name)s" còn %(n)s việc con; xử lý việc con trước.', name=rec.name, n=len(children)))
        if 'timesheet_ids' in rec._fields and rec.timesheet_ids:
            out.append(self.env._('"%(name)s" đã có %(n)s dòng chấm giờ; giữ việc làm bằng chứng.', name=rec.name,
                                  n=len(rec.timesheet_ids)))
        return out

    def impacts(self, recs, operation, options):
        if operation == 'purge':
            return [self.env._('Xóa vĩnh viễn việc cá nhân cùng tin nhắn/đính kèm của chính việc.')]
        return [self.env._('Lưu trữ / khôi phục việc cá nhân; không gửi thông báo.')]
