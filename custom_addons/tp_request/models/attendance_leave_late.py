# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Attendance-integrated Leave & Late-Arrival workflow helpers, reconciliation & RPCs (DEC-080)."""
import json
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

from .request_common import (
    DIRECT_MANAGER_SOURCES,
    LEAVE_KINDS,
    LEAVE_UNITS,
    active_internal_users,
    compute_late_arrival_details,
    compute_leave_workdays,
    fold_text,
    format_date_vn,
    format_dt_local,
    internal,
    is_live_admin_user,
    is_original_admin_user,
    original_admin_users,
    resolve_attendance_day_schedule,
    resolve_direct_manager,
)
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    can as att_can,
)
from odoo.addons.tp_hr_attendance.models.attendance_common import (
    internal as att_internal,
)

ATTENDANCE_HANDLER_KINDS = ('leave_request', 'late_arrival', 'attendance_correction')


def _overlap_units(u1, u2):
    """Return True if two leave units on the same working day overlap."""
    a = u1 or 'full_day'
    b = u2 or 'full_day'
    if a == 'full_day' or b == 'full_day':
        return True
    return a == b


class TpRequestAttendanceLeaveLate(models.Model):
    _inherit = 'tp.request'

    # ------------------------------------------------------------------ Validation & Period Lock Helpers
    def _tp_check_leave_overlap(self, employee, date_from, date_to, leave_unit='full_day', working_dates=None, exclude_id=None):
        """Block overlapping pending/approved leave requests; allow non-overlapping morning+afternoon halves."""
        if not employee or not date_from or not date_to:
            return ''
        ex_id = exclude_id if exclude_id is not None else (self.id if self.id else 0)
        dom = [
            ('company_id', '=', (self.company_id or self.env.company).id),
            ('requester_employee_id', '=', employee.id),
            ('handler_kind', '=', 'leave_request'),
            ('approval_state', 'in', ('pending', 'approved')),
            ('leave_date_from', '<=', date_to),
            ('leave_date_to', '>=', date_from),
        ]
        if ex_id:
            dom.append(('id', '!=', int(ex_id)))
        existing = self.env['tp.request'].sudo().search(dom, order='leave_date_from asc, id asc')
        target_dates = set(working_dates or [])
        if not target_dates:
            cur = date_from
            while cur <= date_to:
                target_dates.add(cur.isoformat())
                cur += timedelta(days=1)

        unit_labels = dict(LEAVE_UNITS)
        for other in existing:
            if not _overlap_units(leave_unit, other.leave_unit):
                continue
            # Intersect actual dates (respecting working_dates snapshot when present)
            other_dates = set()
            if other.leave_workdays_detail_json:
                try:
                    info = json.loads(other.leave_workdays_detail_json)
                    other_dates = set(info.get('working_dates') or [])
                except (json.JSONDecodeError, TypeError):
                    other_dates = set()
            if not other_dates and other.leave_date_from and other.leave_date_to:
                cur = other.leave_date_from
                while cur <= other.leave_date_to:
                    other_dates.add(cur.isoformat())
                    cur += timedelta(days=1)
            hit = sorted(target_dates & other_dates)
            if hit:
                d_str = format_date_vn(fields.Date.from_string(hit[0]))
                st_lbl = 'đang chờ duyệt' if other.approval_state == 'pending' else 'đã duyệt'
                u_lbl = unit_labels.get(other.leave_unit or 'full_day', 'Cả ngày')
                return _(
                    'Ngày %(date)s bị trùng với đơn nghỉ phép %(code)s (%(unit)s, %(state)s). '
                    'Vui lòng chọn khoảng ngày khác hoặc thu hồi đơn cũ trước khi gửi.',
                    date=d_str, code=other.code, unit=u_lbl, state=st_lbl,
                )
        return ''

    def _tp_check_late_overlap(self, employee, late_date, exclude_id=None):
        """Block duplicate pending/approved late-arrival requests on the same date."""
        if not employee or not late_date:
            return ''
        ex_id = exclude_id if exclude_id is not None else (self.id if self.id else 0)
        dom = [
            ('company_id', '=', (self.company_id or self.env.company).id),
            ('requester_employee_id', '=', employee.id),
            ('handler_kind', '=', 'late_arrival'),
            ('approval_state', 'in', ('pending', 'approved')),
            ('late_date', '=', late_date),
        ]
        if ex_id:
            dom.append(('id', '!=', int(ex_id)))
        other = self.env['tp.request'].sudo().search(dom, limit=1)
        if other:
            st_lbl = 'đang chờ duyệt' if other.approval_state == 'pending' else 'đã duyệt'
            return _(
                'Ngày %(date)s đã có đơn xin đi muộn %(code)s (dự kiến %(time)s, %(state)s). '
                'Không thể gửi trùng đơn xin đi muộn cho cùng ngày.',
                date=format_date_vn(late_date),
                code=other.code,
                time=other.late_expected_time or '—',
                state=st_lbl,
            )
        return ''

    def _tp_affected_attendance_range(self):
        self.ensure_one()
        if self.handler_kind == 'leave_request' and self.leave_date_from and self.leave_date_to:
            return self.leave_date_from, self.leave_date_to
        if self.handler_kind == 'late_arrival' and self.late_date:
            return self.late_date, self.late_date
        return False, False

    def _tp_locked_attendance_periods(self, date_from, date_to):
        if not date_from or not date_to or 'tp.hr.attendance.period' not in self.env:
            return self.env.get('tp.hr.attendance.period', [])
        company = self.company_id or self.env.company
        return self.env['tp.hr.attendance.period'].sudo().search([
            ('company_id', '=', company.id),
            ('state', '=', 'locked'),
            ('date_from', '<=', date_to),
            ('date_to', '>=', date_from),
        ], order='date_from asc')

    def _tp_check_attendance_period_lock_submit(self, date_from, date_to):
        locked = self._tp_locked_attendance_periods(date_from, date_to)
        if locked:
            names = ', '.join(p.name or f'{format_date_vn(p.date_from)}–{format_date_vn(p.date_to)}' for p in locked[:2])
            return _(
                'Khoảng thời gian nằm trong kỳ chấm công đã chốt (%(periods)s). '
                'Không thể tự gửi đơn áp dụng vào kỳ đã chốt; vui lòng liên hệ Admin hệ thống.',
                periods=names,
            )
        return ''

    def _tp_assert_attendance_period_amendment(self, action_label='xử lý đơn', reason=''):
        """Protect locked attendance periods on approve/invalidate without silently reopening periods."""
        self.ensure_one()
        d_from, d_to = self._tp_affected_attendance_range()
        locked = self._tp_locked_attendance_periods(d_from, d_to)
        if not locked:
            return
        can_lock = bool(att_can(self.env, 'lock', self.company_id)) if 'tp.hr.attendance.period' in self.env else False
        if not can_lock or not is_original_admin_user(self.env.user, company=self.company_id, lock=True):
            names = ', '.join(p.name or f'{format_date_vn(p.date_from)}–{format_date_vn(p.date_to)}' for p in locked[:2])
            raise UserError(_(
                'Không thể %(action)s vì ngày công thuộc kỳ chấm công đã chốt (%(periods)s). '
                'Chỉ Admin hệ thống có quyền quản lý kỳ chốt mới được can thiệp kèm lý do.',
                action=action_label, periods=names,
            ))
        clean = (reason or '').strip()
        if not clean:
            raise UserError(_(
                'Ngày công thuộc kỳ chấm công đã chốt. Bắt buộc nhập lý do rõ ràng để ghi nhận nhật ký điều chỉnh kỳ chốt.',
            ))
        # Record immutable period amendment audit and bump period version WITHOUT opening the period!
        if 'tp.hr.attendance.log' in self.env:
            for period in locked:
                att_internal(period).write({'version': (period.version or 1) + 1})
                self.env['tp.hr.attendance.log']._tp_log(period, 'period_amend', {
                    'request_id': self.id,
                    'request_code': self.code,
                    'handler_kind': self.handler_kind,
                    'action': action_label,
                    'employee_id': self.requester_employee_id.id or False,
                    'reason': clean,
                    'period_version': period.version,
                    'date_from': d_from.isoformat() if d_from else '',
                    'date_to': d_to.isoformat() if d_to else '',
                })

    def _tp_sync_attendance_derived_fields(self):
        """Synchronize backend-computed fields for leave_request and late_arrival drafts cleanly."""
        self.ensure_one()
        emp = self._tp_own_employee(self.requester_user_id, self.company_id) or self.requester_employee_id
        if self.handler_kind == 'leave_request' and self.leave_date_from and self.leave_date_to and self.leave_date_to >= self.leave_date_from:
            calc = compute_leave_workdays(
                self.env, self.company_id, emp.sudo().department_id if emp else False,
                self.leave_date_from, self.leave_date_to, self.leave_unit or 'full_day',
            )
            if calc.get('ok'):
                internal(self).write({
                    'leave_days_count': calc['days_count'],
                    'leave_duration_hours': calc.get('duration_hours') or 0.0,
                    'leave_workdays_detail_json': json.dumps({
                        'working_dates': calc.get('working_dates') or [],
                        'excluded_dates': calc.get('excluded_dates') or [],
                        'session_window': calc.get('session_window') or '',
                        'schedule_source': calc.get('schedule_source') or '',
                        'schedule_label': calc.get('schedule_label') or '',
                    }, ensure_ascii=False),
                })
        elif self.handler_kind == 'late_arrival' and self.late_date:
            lcalc = compute_late_arrival_details(
                self.env, emp, self.company_id, self.late_date, self.late_expected_time,
                exclude_request_id=self.id,
            )
            if lcalc.get('ok'):
                internal(self).write({
                    'late_schedule_start': lcalc['schedule_start'],
                    'late_expected_time': lcalc['expected_time'],
                    'late_minutes': lcalc['late_minutes'],
                    'late_is_retroactive': bool(lcalc['is_retroactive']),
                    'late_schedule_note': lcalc.get('schedule_note') or False,
                })

    # ------------------------------------------------------------------ Presentation & Notification Helpers
    def _tp_decided_step(self):
        self.ensure_one()
        cur_ver = self._tp_active_cycle_version()
        decided = self.step_ids.filtered(
            lambda s: s.request_version == cur_ver and s.state in ('approved', 'rejected', 'returned') and s.decided_by_id,
        ).sorted(lambda s: (s.decided_at or fields.Datetime.now(), s.id), reverse=True)[:1]
        if not decided:
            decided = self.step_ids.filtered(
                lambda s: s.state in ('approved', 'rejected', 'returned') and s.decided_by_id,
            ).sorted(lambda s: (s.decided_at or fields.Datetime.now(), s.id), reverse=True)[:1]
        return decided

    def _tp_decided_by_name(self):
        self.ensure_one()
        if self.approval_state == 'invalidated' and self.invalidated_by_id:
            return self.invalidated_by_id.sudo().name
        st = self._tp_decided_step()
        return st.decided_by_id.sudo().name if st and st.decided_by_id else ''

    def _tp_decided_summary(self):
        self.ensure_one()
        if self.approval_state == 'approved':
            st = self._tp_decided_step()
            who = st.decided_by_id.sudo().name if st and st.decided_by_id else ''
            when = format_dt_local(st.decided_at if st and st.decided_at else self.approved_at)
            if who:
                return f'Đã được {who} phê duyệt' + (f' lúc {when}' if when else '')
            return 'Đã phê duyệt' + (f' lúc {when}' if when else '')
        if self.approval_state == 'rejected':
            st = self._tp_decided_step()
            who = st.decided_by_id.sudo().name if st and st.decided_by_id else ''
            when = format_dt_local(st.decided_at if st else False)
            if who:
                return f'Đã bị {who} từ chối' + (f' lúc {when}' if when else '')
            return 'Đã từ chối'
        if self.approval_state == 'returned':
            st = self._tp_decided_step()
            who = st.decided_by_id.sudo().name if st and st.decided_by_id else ''
            if who:
                return f'{who} yêu cầu bổ sung'
            return 'Cần bổ sung'
        if self.approval_state == 'invalidated':
            who = self.invalidated_by_id.sudo().name if self.invalidated_by_id else ''
            when = format_dt_local(self.invalidated_at)
            return f'Đã vô hiệu lực bởi {who}' + (f' lúc {when}' if when else '') if who else 'Đã vô hiệu lực'
        if self.approval_state == 'withdrawn':
            return 'Người gửi đã thu hồi'
        return ''

    def _tp_already_decided_message(self):
        self.ensure_one()
        if self.approval_state == 'approved':
            summary = self._tp_decided_summary()
            return _('%s. Bạn không cần phê duyệt tiếp.', summary)
        if self.approval_state == 'rejected':
            summary = self._tp_decided_summary()
            return _('%s. Không thể phê duyệt trên phiên bản cũ.', summary)
        if self.approval_state == 'withdrawn':
            return _('Đơn đã được người gửi thu hồi trước thao tác này.')
        if self.approval_state == 'invalidated':
            return _('Đơn đã bị vô hiệu lực trước thao tác này.')
        return ''

    def _tp_attendance_time_summary(self):
        self.ensure_one()
        if self.handler_kind == 'leave_request':
            d1 = format_date_vn(self.leave_date_from)
            d2 = format_date_vn(self.leave_date_to)
            u_lbl = dict(LEAVE_UNITS).get(self.leave_unit or 'full_day', 'Cả ngày')
            days = self.leave_days_count or 0.0
            days_txt = f'{days:g} ngày'
            if d1 and d2 and d1 != d2:
                return f'{d1} – {d2} ({days_txt})'
            if d1:
                return f'{d1} · {u_lbl} ({days_txt})'
            return days_txt
        if self.handler_kind == 'late_arrival':
            d = format_date_vn(self.late_date)
            exp = self.late_expected_time or '—'
            mins = int(self.late_minutes or 0)
            parts = [p for p in (d, f'Có mặt {exp}', f'+{mins} phút' if mins else '') if p]
            return ' · '.join(parts)
        if self.handler_kind == 'attendance_correction' and self.att_work_date:
            return format_date_vn(self.att_work_date)
        return ''

    def _tp_concise_notification_summary(self, status_text, actor_name=''):
        """Concise, privacy-safe notification line: sender, type, time, status (never full sensitive reason/files)."""
        self.ensure_one()
        req_name = self.requester_name_snap or self.requester_user_id.sudo().name
        kind_lbl = 'Nghỉ phép' if self.handler_kind == 'leave_request' else 'Xin đi muộn'
        time_lbl = self._tp_attendance_time_summary() or '—'
        tail = f'{status_text} ({actor_name})' if actor_name else status_text
        prefix = f'[{self.code}] ' if self.code else ''
        return f'{prefix}{req_name} · {kind_lbl} · {time_lbl} · {tail}.'

    def _tp_push_decision_bus_to_peers(self, peer_users, event_type):
        """Wake remaining approvers' browsers so badges & lists update immediately without duplicate inbox alerts."""
        self.ensure_one()
        peers = active_internal_users(peer_users, company=self.company_id)
        if not peers or 'bus.bus' not in self.env:
            return
        payload = {
            'request_id': self.id,
            'code': self.code,
            'event': event_type,
            'approval_state': self.approval_state,
            'execution_state': self.execution_state,
            'decided_summary': self._tp_decided_summary(),
        }
        Bus = self.env['bus.bus'].sudo()
        for u in peers:
            Bus._sendone(u, 'tp_request/updated', payload)

    def _tp_notify_attendance_bus(self):
        """Notify Attendance views (Công của tôi, Bảng chấm công, Tổng quan) to refresh live."""
        self.ensure_one()
        if 'bus.bus' not in self.env:
            return
        d_from, _d_to = self._tp_affected_attendance_range()
        group = self.env.ref('base.group_user', raise_if_not_found=False)
        if group:
            self.env['bus.bus'].sudo()._sendone(group, 'tp_hr_attendance/updated', {
                'source': 'tp_request',
                'request_id': self.id,
                'handler_kind': self.handler_kind,
                'approval_state': self.approval_state,
                'dates': [d_from.isoformat()] if d_from else [],
            })

    # ------------------------------------------------------------------ Live Reconciliation on Manager / Transfer Change
    @api.model
    def _tp_reconcile_pending_attendance_approvers(self, employee_ids, reason=''):
        """Keep pending Leave/Late requests aligned when an employee's manager or department changes."""
        emp_ids = [int(eid) for eid in (employee_ids or []) if eid]
        if not emp_ids:
            return 0
        pending = self.sudo().search([
            ('requester_employee_id', 'in', emp_ids),
            ('approval_state', '=', 'pending'),
            ('handler_kind', 'in', ('leave_request', 'late_arrival')),
        ])
        updated = 0
        Dec = internal(self.env['tp.request.step.decision'])
        for req in pending:
            step = req.current_step_id
            if not step or step.state != 'pending' or step.approver_rule != 'direct_manager_and_system_admins' or step.transferred:
                continue
            emp = req.requester_employee_id.sudo()
            mgr_info = resolve_direct_manager(self.env, emp, company=req.company_id)
            mgr_user = mgr_info['user'] if mgr_info['state'] == 'ok' else self.env['res.users']
            sys_admins = original_admin_users(self.env, company=req.company_id)
            new_pool = (mgr_user | sys_admins) - req.requester_user_id
            old_pool = step.eligible_user_ids
            if set(new_pool.ids) == set(old_pool.ids):
                continue

            removed = old_pool - new_pool
            added = new_pool - old_pool
            internal(step).write({'eligible_user_ids': [Command.set(new_pool.ids)]})
            # Update step decisions: skip removed pending voters, add new pending voters
            if removed:
                rem_decs = step.decision_ids.filtered(lambda d: d.user_id in removed and d.decision == 'pending')
                if rem_decs:
                    internal(rem_decs).write({'decision': 'skipped'})
            existing_uids = set(step.decision_ids.mapped('user_id').ids)
            for u in added:
                if u.id not in existing_uids:
                    Dec.create({
                        'step_id': step.id,
                        'request_id': req.id,
                        'user_id': u.id,
                        'decision': 'pending',
                        'request_version': step.request_version,
                    })
            internal(req).write({
                'current_approver_ids': [Command.set(new_pool.ids)],
                'all_approver_ids': [Command.set(sorted(set(req.all_approver_ids.ids) | set(new_pool.ids)))],
                'direct_manager_employee_id': mgr_info['employee'].id if mgr_info['state'] == 'ok' and mgr_info['employee'] else False,
                'direct_manager_user_id': mgr_user.id if mgr_user else False,
                'direct_manager_source': mgr_info['source'],
                'direct_manager_warning': mgr_info['message'] if mgr_info['state'] != 'ok' else False,
                'route_needs_review': bool(mgr_info['state'] != 'ok'),
                'version': req.version + 1,
            })
            old_names = ', '.join(old_pool.sudo().mapped('name')) or '—'
            new_names = ', '.join(new_pool.sudo().mapped('name')) or '—'
            note_txt = _('Cập nhật người xử lý do thay đổi quản lý/điều chuyển nhân sự: %(old)s → %(new)s.',
                         old=old_names, new=new_names)
            if reason:
                note_txt = f'{note_txt} ({reason})'
            req._tp_record_history(
                'reroute', state_before='pending', state_after='pending',
                step_name=step.name, note=note_txt,
            )
            if removed:
                req._tp_close_stale_notifications(removed)
                req._tp_push_decision_bus_to_peers(removed, 'rerouted')
            if added:
                req._tp_notify_internal(
                    added,
                    _('Đơn chấm công chuyển sang bạn xử lý'),
                    req._tp_concise_notification_summary('Chờ duyệt (chuyển người xử lý)'),
                    event_type='pending_approval',
                )
            updated += 1
        return updated

    # ------------------------------------------------------------------ Attendance Quick Form Context RPCs
    @api.model
    def _tp_ensure_attendance_type(self, code):
        """Find active HR_LEAVE or HR_LATE_ARRIVAL type in current company."""
        company = self.env.company
        return self.env['tp.request.type'].sudo().search([
            ('code', '=', code),
            ('active', '=', True),
            ('company_id', 'in', [False, company.id]),
        ], order='company_id desc, id asc', limit=1)

    @api.model
    def _tp_safe_handover_colleagues(self, company, exclude_emp_id=0):
        """Public directory list of active company colleagues for leave handover selection."""
        emps = self.env['hr.employee.public'].sudo(False).search([
            ('company_id', '=', company.id),
            ('active', '=', True),
            ('id', '!=', int(exclude_emp_id or 0)),
        ], order='name, id', limit=300)
        return [{
            'id': e.id,
            'name': e.name or '',
            'code': e.tp_employee_code or '',
            'department': e.department_id.name if e.department_id else '',
        } for e in emps]

    @api.model
    def tp_attendance_leave_context(self, date_from=None, date_to=None, leave_unit='full_day', request_id=None):
        """Return authoritative backend context + live preview for the Leave Request modal in Chấm công."""
        company = self.env.company
        user = self.env.user
        emp = self._tp_own_employee(user, company)
        rtype = self._tp_ensure_attendance_type('HR_LEAVE')
        today = fields.Date.context_today(user)
        d_from = fields.Date.from_string(date_from) if date_from else today
        d_to = fields.Date.from_string(date_to) if date_to else d_from
        unit = leave_unit or 'full_day'
        if unit != 'full_day':
            d_to = d_from

        dept = emp.sudo().department_id if emp else False
        sched = resolve_attendance_day_schedule(self.env, company, department=dept, target_date=d_from)
        calc = compute_leave_workdays(self.env, company, dept, d_from, d_to, unit)
        preview = (
            rtype._tp_resolve_route_preview(user, company=company, employee=emp)
            if rtype else {'can_submit': False, 'missing_reasons': ['Chưa cấu hình loại đơn Nghỉ phép (HR_LEAVE).'], 'route': {}}
        )
        route = preview.get('route') or {}
        overlap_error = ''
        period_lock_error = ''
        if calc.get('ok'):
            checker = self.new({'company_id': company.id, 'requester_user_id': user.id})
            overlap_error = checker._tp_check_leave_overlap(
                emp, d_from, d_to, unit, working_dates=calc.get('working_dates'),
                exclude_id=int(request_id or 0),
            )
            period_lock_error = checker._tp_check_attendance_period_lock_submit(d_from, d_to)

        return {
            'type_id': rtype.id if rtype else False,
            'type_name': rtype.name if rtype else 'Nghỉ phép / Nghỉ việc riêng',
            'employee': {
                'id': emp.id if emp else False,
                'name': emp.sudo().name if emp else user.name,
                'code': emp.sudo().tp_employee_code if emp else '',
                'department_id': dept.id if dept else False,
                'department_name': dept.sudo().name if dept else 'Chưa khai báo',
                'is_virtual_dept': bool(dept and dept.sudo().tp_department_kind == 'virtual'),
            },
            'direct_manager': route.get('direct_manager'),
            'direct_manager_source': route.get('direct_manager_source') or 'missing',
            'direct_manager_source_label': route.get('direct_manager_source_label') or dict(DIRECT_MANAGER_SOURCES).get('missing'),
            'direct_manager_warning': route.get('direct_manager_warning') or '',
            'recipients': route.get('recipients') or [],
            'policy_label': route.get('policy_label') or 'Chỉ cần 1 người duyệt là đơn có hiệu lực',
            'can_submit_route': bool(preview.get('can_submit')),
            'route_missing_reasons': preview.get('missing_reasons') or [],
            'leave_kinds': [{'key': k, 'label': v} for k, v in LEAVE_KINDS],
            'leave_units': [{'key': k, 'label': v} for k, v in LEAVE_UNITS],
            'handover_employees': self._tp_safe_handover_colleagues(company, exclude_emp_id=emp.id if emp else 0),
            'schedule': {
                'source': sched['source'],
                'source_label': sched['source_label'],
                'start_str': sched['start_str'],
                'end_str': sched['end_str'],
                'half_day_configured': bool(sched['half_day_configured']),
                'missing_half_day_reason': sched['missing_half_day_reason'],
                'morning_window': f"{sched['morning_window'][0]:g}h–{sched['morning_window'][1]:g}h" if sched['morning_window'] else '',
                'afternoon_window': f"{sched['afternoon_window'][0]:g}h–{sched['afternoon_window'][1]:g}h" if sched['afternoon_window'] else '',
            },
            'calculation': {
                'ok': bool(calc.get('ok')),
                'error': calc.get('error') or '',
                'missing_half_day_config': bool(calc.get('missing_half_day_config')),
                'days_count': calc.get('days_count') or 0.0,
                'duration_hours': calc.get('duration_hours') or 0.0,
                'session_window': calc.get('session_window') or '',
                'working_dates': calc.get('working_dates') or [],
                'excluded_dates': calc.get('excluded_dates') or [],
            },
            'overlap_error': overlap_error,
            'period_lock_error': period_lock_error,
            'leave_balance_configured': False,
            'leave_balance_note': 'Hệ thống hiện chưa thiết lập quỹ số dư phép năm; đơn vẫn được duyệt và đồng bộ đầy đủ lên bảng công.',
        }

    @api.model
    def tp_attendance_late_context(self, late_date=None, expected_time=None, request_id=None):
        """Return authoritative backend context + live minute calculation for the Late-Arrival modal in Chấm công."""
        company = self.env.company
        user = self.env.user
        emp = self._tp_own_employee(user, company)
        rtype = self._tp_ensure_attendance_type('HR_LATE_ARRIVAL')
        today = fields.Date.context_today(user)
        d_late = fields.Date.from_string(late_date) if late_date else today
        dept = emp.sudo().department_id if emp else False

        calc = compute_late_arrival_details(
            self.env, emp, company, d_late, expected_time or '',
            exclude_request_id=int(request_id or 0) or None,
        )
        sched = calc.get('schedule') or resolve_attendance_day_schedule(self.env, company, department=dept, target_date=d_late)
        preview = (
            rtype._tp_resolve_route_preview(user, company=company, employee=emp)
            if rtype else {'can_submit': False, 'missing_reasons': ['Chưa cấu hình loại đơn Xin đi muộn (HR_LATE_ARRIVAL).'], 'route': {}}
        )
        route = preview.get('route') or {}
        checker = self.new({'company_id': company.id, 'requester_user_id': user.id})
        overlap_error = checker._tp_check_late_overlap(emp, d_late, exclude_id=int(request_id or 0))
        period_lock_error = checker._tp_check_attendance_period_lock_submit(d_late, d_late)

        return {
            'type_id': rtype.id if rtype else False,
            'type_name': rtype.name if rtype else 'Xin đi muộn',
            'employee': {
                'id': emp.id if emp else False,
                'name': emp.sudo().name if emp else user.name,
                'code': emp.sudo().tp_employee_code if emp else '',
                'department_id': dept.id if dept else False,
                'department_name': dept.sudo().name if dept else 'Chưa khai báo',
                'is_virtual_dept': bool(dept and dept.sudo().tp_department_kind == 'virtual'),
            },
            'direct_manager': route.get('direct_manager'),
            'direct_manager_source': route.get('direct_manager_source') or 'missing',
            'direct_manager_source_label': route.get('direct_manager_source_label') or dict(DIRECT_MANAGER_SOURCES).get('missing'),
            'direct_manager_warning': route.get('direct_manager_warning') or '',
            'recipients': route.get('recipients') or [],
            'policy_label': route.get('policy_label') or 'Chỉ cần 1 người duyệt là đơn có hiệu lực',
            'can_submit_route': bool(preview.get('can_submit')),
            'route_missing_reasons': preview.get('missing_reasons') or [],
            'schedule': {
                'source': sched['source'],
                'source_label': sched['source_label'],
                'start_str': calc.get('schedule_start') or sched['start_str'],
                'end_str': calc.get('schedule_end') or sched['end_str'],
                'is_workday': bool(sched['is_workday']),
                'is_holiday': bool(sched['is_holiday']),
                'holiday_name': sched['holiday_name'],
                'is_rest_day': bool(sched['is_rest_day']),
            },
            'calculation': {
                'ok': bool(calc.get('ok')),
                'error': calc.get('error') or '',
                'field_id': calc.get('field_id') or '',
                'schedule_start': calc.get('schedule_start') or sched['start_str'],
                'expected_time': calc.get('expected_time') or (expected_time or ''),
                'late_minutes': int(calc.get('late_minutes') or 0),
                'is_retroactive': bool(calc.get('is_retroactive')),
                'schedule_note': calc.get('schedule_note') or '',
            },
            'overlap_error': overlap_error,
            'period_lock_error': period_lock_error,
        }

    # ------------------------------------------------------------------ Attendance-Scoped List, Counts & Menu Gate
    @api.model
    def _tp_user_attendance_approval_capabilities(self, user=None, company=None):
        """Determine whether caller can see 'Cần tôi duyệt' & 'Đã xử lý' in Chấm công."""
        user = user or self.env.user
        company = company or self.env.company
        is_sys = is_original_admin_user(user, company=company)
        is_live_adm = is_live_admin_user(user, company=company)
        is_hr_mgr = bool(user.has_group('hr.group_hr_manager'))

        # Check if user is direct manager of >=1 active employee or manager of >=1 active department
        own_emp = self._tp_own_employee(user, company)
        has_reports = False
        if own_emp:
            has_reports = bool(self.env['hr.employee'].sudo().search_count([
                ('company_id', '=', company.id),
                ('active', '=', True),
                ('parent_id', '=', own_emp.id),
                ('id', '!=', own_emp.id),
            ]))
            if not has_reports:
                has_reports = bool(self.env['hr.department'].sudo().search_count([
                    ('company_id', '=', company.id),
                    ('active', '=', True),
                    ('manager_id', '=', own_emp.id),
                ]))

        pending_live = self._tp_live_attendance_to_approve_ids(user=user, company=company)
        has_handled = bool(self.env['tp.request'].search_count([
            ('company_id', '=', company.id),
            ('handler_kind', 'in', ATTENDANCE_HANDLER_KINDS),
            ('approval_state', '!=', 'draft'),
            '|', ('step_ids.decided_by_id', '=', user.id), ('all_approver_ids', 'in', [user.id]),
        ]))
        can_see_to_approve = bool(is_sys or has_reports or bool(pending_live))
        can_see_processed = bool(can_see_to_approve or is_live_adm or is_hr_mgr or has_handled)
        return {
            'is_system_admin': is_sys,
            'is_live_admin': is_live_adm,
            'has_direct_reports': has_reports,
            'pending_to_approve_ids': pending_live,
            'can_see_to_approve': can_see_to_approve,
            'can_see_processed': can_see_processed,
        }

    @api.model
    def _tp_live_attendance_to_approve_ids(self, user=None, company=None):
        """Return IDs of pending attendance requests caller is LIVE-authorized to decide right now."""
        user = user or self.env.user
        company = company or self.env.company
        is_sys = is_original_admin_user(user, company=company)
        # Candidate pending attendance requests visible to caller
        base_dom = [
            ('company_id', '=', company.id),
            ('handler_kind', 'in', ATTENDANCE_HANDLER_KINDS),
            ('approval_state', '=', 'pending'),
            ('requester_user_id', '!=', user.id),
        ]
        if not is_sys:
            base_dom.append(('current_approver_ids', 'in', [user.id]))
        candidates = self.search(base_dom, order='submitted_at desc, id desc')
        valid_ids = []
        for rec in candidates:
            step = rec.current_step_id
            if not step or step.state != 'pending':
                continue
            if rec.handler_kind == 'attendance_correction':
                if is_live_admin_user(user, company=company):
                    valid_ids.append(rec.id)
                continue
            if rec._tp_user_valid_for_step(step, user, lock=False):
                valid_ids.append(rec.id)
        return valid_ids

    @api.model
    def tp_attendance_request_counts(self):
        """Live badge counts & menu visibility flags for Chấm công -> Yêu cầu chấm công."""
        uid = self.env.uid
        company = self.env.company
        caps = self._tp_user_attendance_approval_capabilities(self.env.user, company)
        mine_pending = self.search_count([
            ('company_id', '=', company.id),
            ('handler_kind', 'in', ATTENDANCE_HANDLER_KINDS),
            ('requester_user_id', '=', uid),
            ('approval_state', '=', 'pending'),
        ])
        mine_returned = self.search_count([
            ('company_id', '=', company.id),
            ('handler_kind', 'in', ATTENDANCE_HANDLER_KINDS),
            ('requester_user_id', '=', uid),
            ('approval_state', '=', 'returned'),
        ])
        return {
            'to_approve': len(caps['pending_to_approve_ids']),
            'mine_pending': mine_pending,
            'mine_returned': mine_returned,
            'can_see_to_approve': caps['can_see_to_approve'],
            'can_see_processed': caps['can_see_processed'],
            'is_system_admin': caps['is_system_admin'],
        }

    @api.model
    def tp_attendance_requests_data(self, mode='mine', params=None):
        """Server-filtered, paginated list of attendance requests inside Chấm công (single source: tp.request)."""
        params = params or {}
        uid = self.env.uid
        company = self.env.company
        caps = self._tp_user_attendance_approval_capabilities(self.env.user, company)

        eff_mode = mode if mode in ('mine', 'to_approve', 'processed', 'company') else 'mine'
        if eff_mode == 'company' and not caps['is_system_admin']:
            raise AccessError(_('Chỉ Admin hệ thống mới được giám sát toàn bộ đơn chấm công toàn công ty.'))
        if eff_mode == 'to_approve' and not caps['can_see_to_approve']:
            return {
                'mode': eff_mode, 'rows': [], 'total': 0, 'page': 1, 'page_size': 20, 'page_count': 1,
                'counts': self.tp_attendance_request_counts(),
                'filter_options': {'departments': [], 'employees': [], 'approvers': []},
                'status_counts': {},
                'can_company_monitor': caps['is_system_admin'],
            }

        base_dom = [
            ('company_id', '=', company.id),
            ('handler_kind', 'in', ATTENDANCE_HANDLER_KINDS),
        ]
        if eff_mode == 'mine':
            mode_dom = [('requester_user_id', '=', uid)]
        elif eff_mode == 'to_approve':
            mode_dom = [('id', 'in', caps['pending_to_approve_ids'] or [0])]
        elif eff_mode == 'processed':
            # Requests caller decided OR participated in that already have a decision (so ANY/OR peers see result!)
            dec_req_ids = self.env['tp.request.step.decision'].sudo().search([
                ('user_id', '=', uid),
                ('decision', 'in', ('approved', 'returned', 'rejected')),
            ]).mapped('request_id').ids
            mode_dom = [
                ('approval_state', 'in', ('approved', 'rejected', 'returned', 'withdrawn', 'invalidated')),
                '|', ('step_ids.decided_by_id', '=', uid),
                '|', ('id', 'in', dec_req_ids),
                ('all_approver_ids', 'in', [uid]),
            ]
        else:  # company supervision for System Admin
            mode_dom = [('approval_state', '!=', 'draft')]

        scope_dom = list(base_dom) + list(mode_dom)

        # Compute status badge counts BEFORE applying status tab filter
        status_counts = {}
        if eff_mode in ('mine', 'processed', 'company'):
            grouped = self._read_group(scope_dom, ['approval_state'], ['__count'])
            raw_map = dict(grouped)
            status_counts = {
                'all': sum(raw_map.values()),
                'draft': raw_map.get('draft', 0),
                'pending': raw_map.get('pending', 0),
                'approved': raw_map.get('approved', 0),
                'returned': raw_map.get('returned', 0),
                'rejected': raw_map.get('rejected', 0),
                'withdrawn_cancelled': raw_map.get('withdrawn', 0) + raw_map.get('invalidated', 0),
            }

        dom = list(scope_dom)

        # Filter: handler_kind (leave_request | late_arrival | attendance_correction)
        hk = (params.get('handler_kind') or '').strip()
        if hk and hk in ATTENDANCE_HANDLER_KINDS:
            dom.append(('handler_kind', '=', hk))

        # Filter: status tab / dropdown
        st = (params.get('status') or '').strip()
        if st and st != 'all':
            if st == 'withdrawn_cancelled':
                dom.append(('approval_state', 'in', ('withdrawn', 'invalidated')))
            elif st in ('draft', 'pending', 'approved', 'returned', 'rejected', 'withdrawn', 'invalidated'):
                dom.append(('approval_state', '=', st))

        # Filter: department_id (only in non-mine modes)
        dept_id = int(params.get('department_id') or 0)
        if dept_id and eff_mode != 'mine':
            dom.append(('department_id', '=', dept_id))

        # Filter: employee / requester_user_id (only in non-mine modes)
        req_uid = int(params.get('requester_user_id') or 0)
        if req_uid and eff_mode != 'mine':
            dom.append(('requester_user_id', '=', req_uid))

        # Filter: approver / processor
        dec_uid = int(params.get('approver_user_id') or 0)
        if dec_uid:
            dom.append(('step_ids.decided_by_id', '=', dec_uid))

        # Filter: date range (matches leave date range, late date, correction date, or submitted date)
        d_from_raw = (params.get('date_from') or '').strip()
        d_to_raw = (params.get('date_to') or '').strip()
        if d_from_raw or d_to_raw:
            d_from = fields.Date.from_string(d_from_raw) if d_from_raw else None
            d_to = fields.Date.from_string(d_to_raw) if d_to_raw else None
            if d_from and d_to and d_to < d_from:
                raise UserError(_('Ngày bắt đầu lọc không được sau ngày kết thúc.'))
            # Leave overlaps [d_from, d_to]; late_date in [d_from, d_to]; att_work_date in [d_from, d_to]
            leave_t = [('handler_kind', '=', 'leave_request')]
            late_t = [('handler_kind', '=', 'late_arrival')]
            att_t = [('handler_kind', '=', 'attendance_correction')]
            if d_from:
                leave_t.append(('leave_date_to', '>=', d_from))
                late_t.append(('late_date', '>=', d_from))
                att_t.append(('att_work_date', '>=', d_from))
            if d_to:
                leave_t.append(('leave_date_from', '<=', d_to))
                late_t.append(('late_date', '<=', d_to))
                att_t.append(('att_work_date', '<=', d_to))
            dom.extend(list(Domain(leave_t) | Domain(late_t) | Domain(att_t)))

        # Filter: search (Vietnamese tone-insensitive on code, title, requester name/code)
        search_q = (params.get('search') or '').strip()
        recs_all = self.search(dom, order='submitted_at desc, create_date desc, id desc')
        if search_q:
            needle = fold_text(search_q)
            recs_all = recs_all.filtered(
                lambda r: needle in fold_text(f'{r.code} {r.title} {r.requester_name_snap} {r.requester_code_snap} {r.department_name_snap}'),
            )

        total = len(recs_all)
        page_size = int(params.get('page_size') or 20)
        if page_size not in (10, 20, 50, 100):
            page_size = 20
        page_count = max(1, -(-total // page_size))
        page = min(max(1, int(params.get('page') or 1)), page_count)
        page_recs = recs_all[(page - 1) * page_size:page * page_size]

        bm_ids = set(self.env['tp.request.bookmark'].search([
            ('user_id', '=', uid), ('request_id', 'in', page_recs.ids),
        ]).mapped('request_id').ids)
        rows = page_recs._tp_prefetch_serialize_rows(bookmarked_ids=bm_ids)
        live_approve_set = set(caps['pending_to_approve_ids'])
        for row, rec in zip(rows, page_recs, strict=True):
            row['can_approve'] = rec.id in live_approve_set
            row['can_withdraw'] = bool(
                rec.requester_user_id.id == uid
                and rec.approval_state in ('draft', 'pending', 'returned')
                and rec.type_id.allow_withdraw,
            )
            row['can_invalidate'] = bool(
                caps['is_system_admin']
                and rec.approval_state == 'approved'
                and rec.requester_user_id.id != uid
                and rec.handler_kind in ('leave_request', 'late_arrival'),
            )

        # Build strictly permission-scoped filter options from records ALREADY in caller's authorized scope_dom
        filter_options = {'departments': [], 'employees': [], 'approvers': []}
        if eff_mode != 'mine':
            scoped_recs = self.search(scope_dom, limit=1000)
            dept_map = {}
            emp_map = {}
            appr_map = {}
            for r in scoped_recs:
                if r.department_id:
                    dept_map[r.department_id.id] = r.department_id.sudo().name
                if r.requester_user_id:
                    emp_map[r.requester_user_id.id] = (r.requester_name_snap or r.requester_user_id.sudo().name)
                for st_rec in r.step_ids:
                    if st_rec.decided_by_id:
                        appr_map[st_rec.decided_by_id.id] = st_rec.decided_by_id.sudo().name
            filter_options = {
                'departments': [{'id': k, 'name': v} for k, v in sorted(dept_map.items(), key=lambda x: x[1].casefold())],
                'employees': [{'id': k, 'name': v} for k, v in sorted(emp_map.items(), key=lambda x: x[1].casefold())],
                'approvers': [{'id': k, 'name': v} for k, v in sorted(appr_map.items(), key=lambda x: x[1].casefold())],
            }

        return {
            'mode': eff_mode,
            'rows': rows,
            'total': total,
            'page': page,
            'page_size': page_size,
            'page_count': page_count,
            'counts': self.tp_attendance_request_counts(),
            'status_counts': status_counts,
            'filter_options': filter_options,
            'can_company_monitor': caps['is_system_admin'],
        }


# ------------------------------------------------------------------ Reconciliation Hooks on HR Changes
class HrEmployeeAttendanceReconcile(models.Model):
    _inherit = 'hr.employee'

    def write(self, vals):
        res = super().write(vals)
        if set(vals) & {'parent_id', 'department_id', 'active'}:
            if 'tp.request' in self.env:
                self.env['tp.request']._tp_reconcile_pending_attendance_approvers(
                    self.ids, reason='Cập nhật hồ sơ nhân sự',
                )
        return res


class HrVersionAttendanceReconcile(models.Model):
    _inherit = 'hr.version'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if 'tp.request' in self.env:
            emp_ids = [r.employee_id.id for r in records if r.employee_id and r.department_id]
            if emp_ids:
                self.env['tp.request']._tp_reconcile_pending_attendance_approvers(
                    emp_ids, reason='Điều chuyển phòng ban',
                )
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'department_id' in vals and 'tp.request' in self.env:
            emp_ids = self.mapped('employee_id').ids
            if emp_ids:
                self.env['tp.request']._tp_reconcile_pending_attendance_approvers(
                    emp_ids, reason='Điều chuyển phòng ban',
                )
        return res


class HrDepartmentAttendanceReconcile(models.Model):
    _inherit = 'hr.department'

    def write(self, vals):
        res = super().write(vals)
        if 'manager_id' in vals and 'tp.request' in self.env:
            emp_ids = self.env['hr.employee'].sudo().search([
                ('department_id', 'in', self.ids), ('active', '=', True),
            ]).ids
            if emp_ids:
                self.env['tp.request']._tp_reconcile_pending_attendance_approvers(
                    emp_ids, reason='Cập nhật trưởng phòng',
                )
        return res


class IrUiMenuAttendanceRequests(models.Model):
    _inherit = 'ir.ui.menu'

    def _visible_menu_ids(self, debug=False):
        visible = set(super()._visible_menu_ids(debug=debug))
        if self.env.su:
            return visible
        # Gate 'Cần tôi duyệt' & 'Đã xử lý' inside Chấm công strictly to accounts with scope
        menu_approve = self.env.ref('tp_request.menu_att_req_to_approve', raise_if_not_found=False)
        menu_processed = self.env.ref('tp_request.menu_att_req_processed', raise_if_not_found=False)
        if not menu_approve and not menu_processed:
            return visible
        if (menu_approve and menu_approve.id in visible) or (menu_processed and menu_processed.id in visible):
            caps = self.env['tp.request']._tp_user_attendance_approval_capabilities(self.env.user, self.env.company)
            if menu_approve and not caps['can_see_to_approve']:
                visible.discard(menu_approve.id)
            if menu_processed and not caps['can_see_processed']:
                visible.discard(menu_processed.id)
        return visible
