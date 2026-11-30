# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Backend-enforced HR, Attendance, and Workflow tools + PII minimization for Trợ lý AI TANPHAT ONE."""
import calendar
import re
from datetime import date, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

from odoo.addons.tp_hr_attendance.models.attendance_common import (
    DEFAULT_TZ,
    HR_MANAGER,
    OFFICER,
    local_today,
)
from odoo.addons.tp_hr_attendance.models.attendance_correction import clock_label
from odoo.addons.tp_hr_attendance.models.attendance_figures import (
    UNDRAWN,
    fold_text,
    late_of,
)
from odoo.addons.tp_hr_attendance.models.attendance_logic import (
    WEEKDAY_FULL_LABELS,
    dates_between,
    month_range,
    week_range,
)
from odoo.addons.tp_hr_attendance.models.attendance_overview import LABELS as ATT_LABELS
from odoo.addons.tp_request.models.request_common import (
    is_live_admin_user,
    resolve_department_head,
)

ALLOWED_CITATION_ACTIONS = frozenset({
    'tp_hr_attendance.action_mine',
    'tp_hr_attendance.action_my_requests',
    'tp_hr_attendance.action_dashboard',
    'tp_hr_attendance.action_board',
    'tp_hr_attendance.action_review',
    'tp_hr_attendance.action_enti_mapping',
    'tp_hr_attendance.action_sources',
    'tp_hr_workspace.action_employees',
    'tp_hr_workspace.action_directory',
    'tp_hr_workspace.action_missing',
    'tp_hr_workspace.action_my_profile',
    'tp_hr_workspace.action_overview',
    'tp_hr_workspace.action_public_overview',
    'tp_hr_workspace.action_departments',
    'tp_hr_workspace.action_contract_documents',
    'tp_request.action_mine',
    'tp_request.action_to_approve',
    'tp_request.action_to_execute',
    'tp_request.action_detail',
    'tp_enterprise_ops.action_enterprise_ops_workspace',
    'tp_enterprise_ops.action_survey_equipment',
    'tp_enterprise_ops.action_recruitment_requisition',
})

SAFE_DIRECT_OPEN_MODELS = frozenset({
    'hr.employee',
    'hr.employee.public',
    'hr.department',
    'tp.hr.attendance.correction',
    'tp.hr.attendance.enti.mapping',
    'tp.request',
    'tp.project.dossier',
    'maintenance.equipment',
    'tp.recruitment.requisition',
})


def _parse_iso_date(val):
    if not val:
        return None
    text = str(val).strip()
    m = re.match(r'^(\d{4})-(\d{1,2})-(\d{1,2})$', text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m_vn = re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', text)
    if m_vn:
        try:
            return date(int(m_vn.group(3)), int(m_vn.group(2)), int(m_vn.group(1)))
        except ValueError:
            return None
    return None


def _parse_month(val, today):
    if not val:
        return month_range(today), today.strftime('%Y-%m')
    text = str(val).strip()
    m = re.match(r'^(\d{4})-(\d{1,2})$', text)
    if not m:
        return month_range(today), today.strftime('%Y-%m')
    y, mo = int(m.group(1)), int(m.group(2))
    if not (2000 <= y <= 2100 and 1 <= mo <= 12):
        return month_range(today), today.strftime('%Y-%m')
    last = calendar.monthrange(y, mo)[1]
    return (date(y, mo, 1), date(y, mo, last)), f'{y:04d}-{mo:02d}'


def _parse_hhmm(val):
    """Normalize HH:MM / HHhMM into float & HH:MM label strictly within 00:00..23:59."""
    if val in (None, False, ''):
        return None, ''
    text = str(val).strip().lower().replace('h', ':')
    m = re.match(r'^(\d{1,2}):(\d{1,2})$', text)
    if not m:
        m_only_h = re.match(r'^(\d{1,2}):?$', text)
        if not m_only_h:
            return None, ''
        hh, mm = int(m_only_h.group(1)), 0
    else:
        hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None, ''
    return hh + mm / 60.0, f'{hh:02d}:{mm:02d}'


LATE_SORT_KEYS = ('late_count', 'late_minutes')


def late_sort_key(row, sort_by):
    """Descending order on one late figure; ``late_minutes = None`` (source incomplete) sorts after known minutes."""
    minutes = row.get('late_minutes')
    count = row.get('late_count') or 0
    if sort_by == 'late_minutes':
        return (minutes is None, -(minutes or 0), -count)
    return (-count, minutes is None, -(minutes or 0))


def late_sort_meta(rows, sort_by):
    """Facts the model needs to answer "nhiều nhất" honestly: the top value, how many people share it, gaps."""
    top = rows[0].get(sort_by) if rows else None
    label = 'số lần đi muộn' if sort_by == 'late_count' else 'số phút đi muộn'
    return {
        'sorted_by': sort_by,
        'top_value': top,
        'top_tie_count': sum(1 for row in rows if row.get(sort_by) == top) if top else 0,
        'late_minutes_unknown_count': sum(1 for row in rows if row.get('late_minutes') is None),
        'sort_note': (
            f'Danh sách đã sắp giảm dần theo {label} trên toàn bộ nhân sự trong phạm vi quyền, trước khi cắt. '
            'Nêu đủ top_tie_count người cùng giá trị cao nhất. late_minutes = null nghĩa là nguồn chưa đủ số phút. '
            'Đây là số liệu thống kê theo nguồn chấm công, không phải đánh giá hay kết luận kỷ luật.'
        ),
    }


class AliasRegistry:
    """Anonymizes colleague names/codes as P001..P999 before sending multi-row data to external LLM."""

    def __init__(self):
        self._emp_to_alias = {}
        self._alias_to_display = {}
        self._next = 1

    def register(self, emp_id, real_name, code=''):
        key = int(emp_id or 0)
        if key <= 0:
            return real_name
        alias = self._emp_to_alias.get(key)
        if not alias:
            alias = f'P{self._next:03d}'
            self._next += 1
            self._emp_to_alias[key] = alias
            label = f'{real_name} ({code})' if code else real_name
            self._alias_to_display[alias] = label
        return alias

    def hydrate_text(self, text):
        """Restore server-approved P001 placeholders back into authorized Vietnamese display names."""
        out = str(text or '')
        for alias, label in sorted(self._alias_to_display.items(), key=lambda kv: -len(kv[0])):
            out = re.sub(rf'\b{re.escape(alias)}\b', label, out)
        return out


class TpAiTools(models.AbstractModel):
    _inherit = 'tp.ai.assistant'

    @api.model
    def _tp_role_profile(self, company=None):
        company = company or self.env.company
        user = self.env.user
        emp = self.env['hr.employee'].sudo().search([
            ('user_id', '=', user.id), ('company_id', '=', company.id),
        ], limit=1)
        is_hr = bool(user.has_group('hr.group_hr_user') or user.has_group(HR_MANAGER))
        is_hr_manager = bool(user.has_group(HR_MANAGER))
        is_att_officer = bool(user.has_group(OFFICER))
        is_admin = bool(is_live_admin_user(user, company=company))
        is_orig_admin = bool(self._tp_is_original_admin(user))
        can_att_all = bool(is_hr_manager or is_att_officer or is_admin)
        can_hr_all = bool(is_hr or is_admin)
        managed_depts = self.env['hr.department'].sudo().search([
            ('company_id', 'in', [company.id, False]),
            ('manager_id.user_id', '=', user.id),
        ])
        managed_dept_ids = self.env['hr.department'].sudo().search([('id', 'child_of', managed_depts.ids)]).ids if managed_depts else []
        req_approver = False
        if 'tp.request' in self.env:
            Req = self.env['tp.request']
            try:
                req_approver = bool(is_admin or Req.search_count(Req._tp_mode_domain('to_approve')))
            except (AccessError, KeyError, AttributeError):
                req_approver = bool(is_admin)
        if is_orig_admin:
            role_label = 'Toàn quyền quản trị (Admin gốc)'
        elif is_admin:
            role_label = 'Toàn quyền quản trị'
        elif is_hr_manager or is_att_officer:
            role_label = 'Quản lý nhân sự & chấm công'
        elif is_hr:
            role_label = 'Nhân sự'
        elif managed_dept_ids:
            role_label = 'Quản lý phòng ban'
        else:
            role_label = 'Tra cứu cá nhân'
        return {
            'user': user,
            'company': company,
            'employee': emp,
            'is_hr': is_hr,
            'is_hr_manager': is_hr_manager,
            'is_attendance_officer': is_att_officer,
            'is_admin': is_admin,
            'is_original_admin': is_orig_admin,
            'can_attendance_all': can_att_all,
            'can_hr_all': can_hr_all,
            'managed_department_ids': managed_dept_ids,
            'role_label': role_label,
            'can_approve': bool(is_admin or req_approver),
        }

    @api.model
    def _tp_make_citation(self, action_xmlid, label, *, res_model=False, res_id=False, params=None, subtitle='', kind='screen'):
        if action_xmlid not in ALLOWED_CITATION_ACTIONS:
            return None
        action = self.env.ref(action_xmlid, raise_if_not_found=False)
        if not action:
            return None
        item = {
            'action_xmlid': action_xmlid,
            'label': str(label or action.name or 'Mở màn hình')[:120],
            'subtitle': str(subtitle or '')[:160],
            'kind': kind,
        }
        if res_model and res_id:
            if res_model not in SAFE_DIRECT_OPEN_MODELS:
                return None
            rec = self.env[res_model].browse(int(res_id)).exists()
            if not rec:
                return None
            try:
                rec.check_access('read')
            except AccessError:
                return None
            if 'company_id' in rec._fields and rec.company_id and rec.company_id.id not in self.env.companies.ids:
                return None
            item['res_model'] = res_model
            item['res_id'] = rec.id
        if isinstance(params, dict) and params:
            # Keep only primitive safe filter hints
            clean_p = {
                k: v for k, v in params.items()
                if k in ('mode', 'date', 'from', 'to', 'month', 'state', 'status', 'department_id', 'search', 'id')
                and isinstance(v, (str, int, float, bool))
            }
            if clean_p:
                item['params'] = clean_p
        return item

    @api.model
    def _tp_resolve_period_params(self, raw_args, today):
        """Resolve period arguments into valid _tp_mine_dataset / tp_overview params."""
        mode = str(raw_args.get('period') or raw_args.get('mode') or '').strip().lower()
        d_from = _parse_iso_date(raw_args.get('date_from') or raw_args.get('from'))
        d_to = _parse_iso_date(raw_args.get('date_to') or raw_args.get('to'))
        single = _parse_iso_date(raw_args.get('work_date') or raw_args.get('date'))
        month_str = str(raw_args.get('month') or '').strip()

        if single and not d_from and not d_to:
            d_from = d_to = single
        if d_from and not d_to:
            d_to = d_from
        if d_to and not d_from:
            d_from = d_to

        if d_from and d_to:
            if d_from > d_to:
                d_from, d_to = d_to, d_from
            return {'mode': 'range', 'from': d_from.isoformat(), 'to': d_to.isoformat()}

        if mode in ('today', 'day'):
            return {'mode': 'range', 'from': today.isoformat(), 'to': today.isoformat()}
        if mode == 'yesterday':
            y = today - timedelta(days=1)
            return {'mode': 'range', 'from': y.isoformat(), 'to': y.isoformat()}
        if mode == 'week':
            s, e = week_range(today)
            return {'mode': 'week', 'date': today.isoformat(), 'from': s.isoformat(), 'to': e.isoformat()}
        if mode == 'last_week':
            s, e = week_range(today - timedelta(days=7))
            return {'mode': 'range', 'from': s.isoformat(), 'to': e.isoformat()}
        if mode == 'last_month':
            prev_end = today.replace(day=1) - timedelta(days=1)
            s, e = month_range(prev_end)
            return {'mode': 'month', 'month': prev_end.strftime('%Y-%m'), 'from': s.isoformat(), 'to': e.isoformat()}
        if month_str:
            (s, e), norm = _parse_month(month_str, today)
            return {'mode': 'month', 'month': norm, 'from': s.isoformat(), 'to': e.isoformat()}

        s, e = month_range(today)
        return {'mode': 'month', 'month': today.strftime('%Y-%m'), 'from': s.isoformat(), 'to': e.isoformat()}

    @api.model
    def _tp_resolve_overview_params(self, raw_args, today, default_period='today'):
        """Resolve period args into tp_overview / _tp_presence parameters (day or range)."""
        args = dict(raw_args or {})
        if not any(args.get(k) for k in ('period', 'mode', 'work_date', 'date', 'date_from', 'from', 'date_to', 'to', 'month')):
            args['period'] = default_period
        p = self._tp_resolve_period_params(args, today)
        d_from = p.get('from') or today.isoformat()
        d_to = p.get('to') or d_from
        if d_from == d_to:
            return {'mode': 'day', 'date': d_from, 'from': d_from, 'to': d_from}
        return {'mode': 'range', 'from': d_from, 'to': d_to}

    @api.model
    def _tp_match_permitted_employees(self, company, employee_query='', dept_id=0, managed_dept_ids=None, use_full_model=False):
        """Find employees inside caller scope supporting both accented SQL ilike and Vietnamese folded match."""
        model_name = 'hr.employee' if use_full_model else 'hr.employee.public'
        Emp = self.env[model_name]
        Emp.check_access('read')
        dom = [('company_id', '=', company.id)]
        if managed_dept_ids is not None:
            dom.append(('department_id', 'in', managed_dept_ids or [0]))
        if dept_id:
            dom.append(('department_id', 'child_of', dept_id))

        q = str(employee_query or '').strip()
        if not q:
            return Emp.search(dom, order='tp_employee_code asc, name asc')

        sql_dom = dom + ['|', ('name', 'ilike', q), ('tp_employee_code', 'ilike', q)]
        found = Emp.search(sql_dom, order='tp_employee_code asc, name asc')
        if found:
            return found

        q_folded = fold_text(q)
        if not q_folded:
            return Emp.browse()
        all_recs = Emp.search(dom, order='tp_employee_code asc, name asc')
        q_tokens = [tok for tok in q_folded.split() if tok]
        matched_ids = []
        for rec in all_recs:
            name_f = fold_text(rec.name or '')
            code_f = fold_text(rec.tp_employee_code or '')
            if q_folded in name_f or q_folded in code_f:
                matched_ids.append(rec.id)
                continue
            if len(q_tokens) > 1 and all(tok in name_f.split() for tok in q_tokens):
                matched_ids.append(rec.id)
        return Emp.browse(matched_ids)

    @api.model
    def _tp_exec_employee_attendance(self, args, profile, today, company, citations_bag, alias_registry):
        """RBAC-enforced employee/team attendance lookup reusing Day._tp_presence & _tp_source_strip."""
        can_all = bool(profile['can_attendance_all'])
        managed_depts = profile.get('managed_department_ids') or []
        if not can_all and not managed_depts:
            return {
                'allowed': False,
                'error': 'Chỉ Quản trị hệ thống, Nhân sự/Chấm công hoặc Trưởng phòng trong phạm vi quản lý mới được tra cứu chấm công của nhân viên khác.',
            }

        Day = self.env['tp.hr.attendance.day']
        Day.check_access('read')

        dept_id = self._tp_find_department_id(args, company)
        if not can_all and dept_id and dept_id not in managed_depts:
            return {
                'allowed': False,
                'error': 'Bạn chỉ được phép tra cứu chấm công nhân viên thuộc phòng ban mình quản lý.',
            }

        employee_query = str(args.get('employee_query') or args.get('query') or '').strip()
        emp_recs = self._tp_match_permitted_employees(
            company,
            employee_query=employee_query,
            dept_id=dept_id,
            managed_dept_ids=None if can_all else managed_depts,
            use_full_model=bool(profile['can_hr_all']),
        )
        if employee_query and not emp_recs:
            cit_board = self._tp_make_citation('tp_hr_attendance.action_board', 'Mở Bảng chấm công', params={'search': employee_query})
            if cit_board:
                citations_bag.append(cit_board)
            return {
                'allowed': True,
                'matched_count': 0,
                'query': employee_query,
                'message': f'Không tìm thấy nhân sự nào khớp "{employee_query}" trong phạm vi quyền hiện tại.',
            }

        ov_params = self._tp_resolve_overview_params(args, today, default_period='today')
        start = date.fromisoformat(ov_params['from'])
        end = date.fromisoformat(ov_params['to'])
        if (end - start).days > 62:
            end = start + timedelta(days=62)

        target_ids = emp_recs.ids
        cells, _has_leave = Day._tp_presence(company, target_ids, start, end, today)
        strip = Day._tp_source_strip(company, today)
        dates = [d for d in dates_between(start, end) if d <= today]
        if not dates:
            dates = [start]

        state_filter = str(args.get('state_filter') or '').strip()
        if state_filter == 'all':
            state_filter = ''

        emp_map = {e.id: e for e in emp_recs}
        records_out = []
        counts_by_state = {}
        day_mode = ov_params['mode'] == 'day'
        # Factual ordering of late figures (DEC-067): sort the whole permitted scope before truncation so
        # "ai đi muộn nhiều nhất" is answered from complete data. A day has one late value, so day mode sorts by minutes.
        sort_by = str(args.get('sort_by') or '').strip()
        if sort_by not in LATE_SORT_KEYS:
            sort_by = 'late_count' if state_filter == 'late' else ''
        if sort_by and day_mode:
            sort_by = 'late_minutes'

        for eid in target_ids:
            emp = emp_map[eid]
            dept_name = emp.department_id.name if emp.department_id else ''
            if day_mode:
                d0 = dates[0]
                cell = cells.get((eid, d0)) or {}
                st = cell.get('state') or 'no_source'
                if st in UNDRAWN:
                    st_label = 'Ngoài lịch làm việc' if d0 > today else 'Ngoài kỳ làm việc'
                else:
                    st_label = cell.get('label') or ATT_LABELS.get(st, st)
                counts_by_state[st_label] = counts_by_state.get(st_label, 0) + 1

                if state_filter:
                    if state_filter == 'attention' and st not in ('missing', 'review'):
                        continue
                    if state_filter == 'late' and not ((late_of(cell) or 0) > 0):
                        continue
                    if state_filter not in ('attention', 'late') and st != state_filter:
                        continue

                alias = alias_registry.register(emp.id, emp.name, emp.tp_employee_code or '')
                late_val = late_of(cell)
                records_out.append({
                    'person': alias,
                    'department': dept_name,
                    'date': f'{d0:%d/%m/%Y}',
                    'weekday': WEEKDAY_FULL_LABELS[d0.weekday()],
                    'in': cell.get('in') or '',
                    'out': cell.get('out') or '',
                    'status': st_label,
                    'state_code': st,
                    'late_minutes': late_val,
                    'source': cell.get('source') or '',
                })
            else:
                worked = 0
                complete = 0
                missing = 0
                review = 0
                absent = 0
                leave = 0
                late_cnt = 0
                late_mins = 0
                late_known = True
                day_rows = []
                for d in dates:
                    cell = cells.get((eid, d)) or {}
                    st = cell.get('state') or 'no_source'
                    if st in UNDRAWN:
                        continue
                    if st in ('working', 'out_recorded', 'missing', 'review'):
                        worked += 1
                    if st == 'out_recorded':
                        complete += 1
                    elif st == 'missing':
                        missing += 1
                    elif st == 'review':
                        review += 1
                    elif st == 'absent':
                        absent += 1
                    elif st == 'leave':
                        leave += 1
                    lv = late_of(cell)
                    if lv is None and st in ('working', 'out_recorded', 'missing', 'review'):
                        late_known = False
                    elif lv and lv > 0:
                        late_cnt += 1
                        late_mins += lv
                    if len(target_ids) <= 3 and len(day_rows) < 20:
                        day_rows.append({
                            'date': f'{d:%d/%m/%Y}',
                            'weekday': WEEKDAY_FULL_LABELS[d.weekday()],
                            'in': cell.get('in') or '',
                            'out': cell.get('out') or '',
                            'status': cell.get('label') or ATT_LABELS.get(st, st),
                            'late_minutes': lv,
                        })
                if state_filter == 'late' and late_cnt == 0:
                    continue
                if state_filter == 'attention' and (missing + review) == 0:
                    continue
                alias = alias_registry.register(emp.id, emp.name, emp.tp_employee_code or '')
                item = {
                    'person': alias,
                    'department': dept_name,
                    'worked_days': worked,
                    'complete_days': complete,
                    'missing_days': missing,
                    'review_days': review,
                    'absent_days': absent,
                    'leave_days': leave,
                    'late_count': late_cnt,
                    'late_minutes': late_mins if late_known else None,
                }
                if day_rows:
                    item['days'] = day_rows
                records_out.append(item)

        sort_meta = {}
        if sort_by:
            records_out.sort(key=lambda row: late_sort_key(row, sort_by))  # stable: ties keep employee-code order
            sort_meta = late_sort_meta(records_out, sort_by)

        max_show = 40 if day_mode else 25
        cit_params = {'mode': 'day', 'date': start.isoformat()} if day_mode else {'mode': 'range', 'from': start.isoformat(), 'to': end.isoformat()}
        if dept_id:
            cit_params['department_id'] = dept_id
        if employee_query and len(target_ids) <= 3:
            cit_params['search'] = emp_recs[0].name if len(target_ids) == 1 else employee_query
        cit_board = self._tp_make_citation('tp_hr_attendance.action_board', 'Mở Bảng chấm công', params=cit_params)
        if cit_board:
            citations_bag.append(cit_board)

        if profile['can_hr_all'] and 1 <= len(emp_recs) <= 3:
            for e in emp_recs:
                cit_emp = self._tp_make_citation(
                    'tp_hr_workspace.action_employees',
                    f"Hồ sơ: {e.name}" + (f" ({e.tp_employee_code})" if e.tp_employee_code else ''),
                    res_model='hr.employee',
                    res_id=e.id,
                    subtitle=e.department_id.name if e.department_id else '',
                )
                if cit_emp:
                    citations_bag.append(cit_emp)

        return {
            'allowed': True,
            'mode': 'day' if day_mode else 'range',
            'range_display': f'{start:%d/%m/%Y}' if day_mode else f'{start:%d/%m/%Y} – {end:%d/%m/%Y}',
            'today': f'{today:%d/%m/%Y}',
            'query': employee_query,
            'matched_count': len(target_ids),
            'filtered_count': len(records_out),
            'truncated': len(records_out) > max_show,
            'disambiguation_needed': bool(employee_query and len(target_ids) > 1),
            'counts_by_state': counts_by_state,
            'records': records_out[:max_show],
            **sort_meta,
            'updated_at': strip.get('updated_at') or '',
            'data_covered_to': strip.get('data_to') or strip.get('latest_date') or '',
            'source_health': strip.get('label') or '',
            'rules_note': (
                'Thiếu giờ vào hoặc ra không bị tính là vắng; ngày chưa đồng bộ nguồn (Chưa có dữ liệu) không bị tính là vắng; '
                'ngày Chủ nhật/nghỉ theo lịch hoặc ngày tương lai không phải vắng.'
            ),
        }

    @api.model
    def _tp_tool_definitions(self, profile):
        """Finite, explicitly typed tool list; excludes HR completeness for non-HR callers."""
        tools = [
            {
                'type': 'function',
                'function': {
                    'name': 'get_my_attendance',
                    'description': (
                        'Tra cứu chấm công cá nhân của CHÍNH người dùng đang đăng nhập từ dữ liệu thật backend '
                        '(ngày công, giờ vào/ra, số lần và phút đi muộn theo nguồn máy/ENTI, ngày cần kiểm tra, trạng thái kỳ khóa, '
                        'cập nhật nguồn). Không tự tính đi muộn theo 08:30; ngày thiếu một lần chấm hoặc chưa đồng bộ nguồn KHÔNG phải vắng.'
                    ),
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'period': {'type': 'string', 'enum': ['month', 'last_month', 'week', 'last_week', 'today', 'yesterday', 'range']},
                            'month': {'type': 'string', 'description': 'YYYY-MM nếu người dùng nêu rõ tháng'},
                            'work_date': {'type': 'string', 'description': 'YYYY-MM-DD hoặc DD/MM/YYYY cho 1 ngày cụ thể'},
                            'date_from': {'type': 'string', 'description': 'YYYY-MM-DD'},
                            'date_to': {'type': 'string', 'description': 'YYYY-MM-DD'},
                            'state_filter': {'type': 'string', 'enum': ['', 'attention', 'missing_in', 'missing_out', 'review', 'out_recorded', 'working', 'absent', 'no_punch', 'no_source', 'rest', 'leave']},
                        },
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'preview_attendance_correction',
                    'description': (
                        'Chuẩn bị bản xem trước Đề nghị điều chỉnh công cho CHÍNH người dùng dựa trên ngày công, giờ chấm hiện có và thông tin người dùng cung cấp. '
                        'TUYỆT ĐỐI không tự gửi duyệt, không tự duyệt, không sửa bảng công và không tự bịa giờ vào/ra.'
                    ),
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'work_date': {'type': 'string', 'description': 'Ngày công cần điều chỉnh (YYYY-MM-DD hoặc DD/MM/YYYY)'},
                            'requested_in': {'type': 'string', 'description': 'Giờ vào thực tế người dùng nêu (HH:MM), để trống nếu chưa nêu'},
                            'requested_out': {'type': 'string', 'description': 'Giờ ra thực tế người dùng nêu (HH:MM), để trống nếu chưa nêu'},
                            'reason': {'type': 'string', 'description': 'Lý do/giải trình người dùng cung cấp'},
                        },
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'search_employee_directory',
                    'description': (
                        'Tra cứu danh bạ nhân sự / thông tin công việc theo đúng quyền đọc của tài khoản (hr.employee với HR/Admin, hr.employee.public với nhân viên thường) '
                        'và xác định Trưởng phòng thực tế từ cấu hình phòng ban. Trả toàn bộ trùng tên để người dùng phân biệt.'
                    ),
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'query': {'type': 'string', 'description': 'Tên, mã nhân viên hoặc email công việc cần tìm'},
                            'department_name': {'type': 'string', 'description': 'Tên phòng ban cần tra cứu hoặc xem trưởng phòng'},
                            'department_id': {'type': 'integer'},
                            'limit': {'type': 'integer'},
                        },
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'get_attendance_issues',
                    'description': (
                        'Tổng hợp chấm công cần kiểm tra: ngày thiếu giờ, dữ liệu cần kiểm tra, đề nghị điều chỉnh chờ xử lý; '
                        'với HR/Chấm công/Admin được xem phạm vi phòng ban/công ty, hồ sơ ENTI chưa ghép và trạng thái đồng bộ nguồn.'
                    ),
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'period': {'type': 'string', 'enum': ['today', 'yesterday', 'week', 'last_week', 'month', 'last_month', 'range']},
                            'month': {'type': 'string'},
                            'work_date': {'type': 'string'},
                            'date_from': {'type': 'string'},
                            'date_to': {'type': 'string'},
                            'department_name': {'type': 'string'},
                            'department_id': {'type': 'integer'},
                        },
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'get_attendance_summary',
                    'description': (
                        'Tổng hợp số liệu chấm công theo kỳ và phòng ban (tính trên toàn bộ tập dữ liệu backend, không lấy riêng trang 1). '
                        'Dùng cho tổng quan quản lý/HR hoặc tổng hợp theo phòng; chỉ có số tổng, không có số của từng người. '
                        'Hỏi ai đi muộn nhiều nhất/ít nhất → dùng get_employee_attendance với state_filter="late" và sort_by.'
                    ),
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'period': {'type': 'string', 'enum': ['today', 'yesterday', 'week', 'last_week', 'month', 'last_month', 'range']},
                            'month': {'type': 'string'},
                            'work_date': {'type': 'string'},
                            'date_from': {'type': 'string'},
                            'date_to': {'type': 'string'},
                            'department_name': {'type': 'string'},
                            'department_id': {'type': 'integer'},
                        },
                    },
                },
            },
            {
                'type': 'function',
                'function': {
                    'name': 'get_my_pending_requests',
                    'description': (
                        'Tra cứu các phiếu đề nghị điều chỉnh công và phiếu Request (nghỉ phép, công tác, khác) đang chờ tôi xử lý/duyệt hoặc do tôi tạo.'
                    ),
                    'parameters': {
                        'type': 'object',
                        'properties': {
                            'limit': {'type': 'integer'},
                        },
                    },
                },
            },
        ]
        # Register profile completeness tool even for regular employees only if checking 'self',
        # and tool enforces hard AccessDenied for colleagues when caller lacks HR/Admin permissions.
        tools.append({
            'type': 'function',
            'function': {
                'name': 'get_profile_completeness',
                'description': (
                    'Rà soát hồ sơ thiếu thông tin cơ bản, tình trạng tài khoản, thống nhất trưởng phòng và hợp đồng sắp hết hạn (chỉ dùng số ngày hạn khi người dùng nêu). '
                    'CHỈ HR/Admin được rà soát toàn công ty hoặc nhân viên khác; nhân viên thường chỉ được xem thiếu thông tin của chính mình nếu có.'
                ),
                'parameters': {
                    'type': 'object',
                    'properties': {
                        'scope': {'type': 'string', 'enum': ['company', 'self']},
                        'department_name': {'type': 'string'},
                        'contract_expiring_within_days': {'type': 'integer', 'description': 'Số ngày tới hạn hợp đồng DO NGƯỜI DÙNG CHỈ ĐỊNH RÕ'},
                    },
                },
            },
        })
        tools.append({
            'type': 'function',
            'function': {
                'name': 'get_employee_attendance',
                'description': (
                    'Tra cứu chi tiết chấm công của MỘT HOẶC NHIỀU NHÂN VIÊN theo tên, mã nhân viên, phòng ban hoặc theo ngày/khoảng ngày '
                    '(ví dụ: "Nam hôm nay có đi làm không?", "Hôm nay ai đi làm / đi muộn / chưa chấm công?", "Bảng công tháng này của Thuỳ Anh", '
                    '"Tháng này ai đi muộn nhiều nhất?" → period="month", state_filter="late", sort_by="late_count" hoặc "late_minutes" nếu hỏi theo số phút). '
                    'Kết quả có sort_by được sắp giảm dần trên toàn bộ phạm vi quyền trước khi cắt, kèm top_value/top_tie_count. '
                    'Admin/HR/Chấm công được xem toàn công ty; Trưởng phòng chỉ xem nhân viên thuộc phòng ban quản lý; nhân viên thường bị từ chối xem chi tiết của đồng nghiệp.'
                ),
                'parameters': {
                    'type': 'object',
                    'properties': {
                        'employee_query': {'type': 'string', 'description': 'Tên hoặc mã nhân viên cần kiểm tra công (bỏ trống nếu hỏi danh sách nhiều người hôm nay/phòng ban)'},
                        'period': {'type': 'string', 'enum': ['today', 'yesterday', 'week', 'last_week', 'month', 'last_month', 'range']},
                        'month': {'type': 'string'},
                        'work_date': {'type': 'string', 'description': 'YYYY-MM-DD hoặc DD/MM/YYYY'},
                        'date_from': {'type': 'string'},
                        'date_to': {'type': 'string'},
                        'department_name': {'type': 'string'},
                        'department_id': {'type': 'integer'},
                        'state_filter': {'type': 'string', 'enum': ['', 'all', 'working', 'out_recorded', 'missing', 'review', 'attention', 'late', 'absent', 'no_punch', 'no_source', 'leave']},
                        'sort_by': {
                            'type': 'string',
                            'enum': ['', *LATE_SORT_KEYS],
                            'description': 'Sắp giảm dần theo số lần (late_count) hoặc số phút (late_minutes) đi muộn; mặc định late_count khi state_filter="late"',
                        },
                    },
                },
            },
        })
        return tools

    @api.model
    def _tp_execute_tool(self, name, args, profile, citations_bag, alias_registry):
        args = dict(args or {})
        today = local_today(DEFAULT_TZ)
        company = profile['company']
        handlers = {
            'get_my_attendance': self._tp_exec_my_attendance,
            'get_employee_attendance': self._tp_exec_employee_attendance,
            'get_attendance_issues': self._tp_exec_attendance_issues,
            'preview_attendance_correction': self._tp_exec_preview_correction,
            'search_employee_directory': self._tp_exec_employee_directory,
            'get_profile_completeness': self._tp_exec_profile_completeness,
            'get_attendance_summary': self._tp_exec_attendance_summary,
            'get_my_pending_requests': self._tp_exec_pending_requests,
        }
        handler = handlers.get(name)
        if not handler:
            return {'ok': False, 'error': 'Công cụ không hợp lệ hoặc không thuộc phạm vi hỗ trợ.'}
        return handler(args, profile, today, company, citations_bag, alias_registry)

    @api.model
    def _tp_find_department_id(self, args, company):
        if args.get('department_id'):
            try:
                dept = self.env['hr.department'].browse(int(args['department_id'])).exists()
                if dept and dept.company_id.id in (company.id, False):
                    return dept.id
            except (TypeError, ValueError):
                return 0
        q = (args.get('department_name') or '').strip()
        if not q:
            return 0
        dept = self.env['hr.department'].search([
            ('company_id', 'in', [company.id, False]),
            ('name', 'ilike', q),
        ], limit=1)
        return dept.id if dept else 0

    @api.model
    def _tp_exec_my_attendance(self, args, profile, today, company, citations_bag, _aliases):
        Day = self.env['tp.hr.attendance.day']
        Day.check_access('read')
        employee = profile['employee']
        if not employee:
            if profile['can_attendance_all'] or profile.get('managed_department_ids'):
                return {
                    'has_employee': False,
                    'can_lookup_others': True,
                    'message': (
                        'Tài khoản quản trị/quản lý hiện tại chưa gắn hồ sơ nhân viên cá nhân nên không có thẻ chấm công riêng, '
                        'nhưng bạn có quyền tra cứu chấm công của nhân viên hoặc phòng ban (ví dụ dùng get_employee_attendance hoặc get_attendance_issues).'
                    ),
                }
            return {
                'has_employee': False,
                'can_lookup_others': False,
                'message': 'Tài khoản của bạn chưa gắn hồ sơ nhân viên trong công ty hiện tại nên chưa có dữ liệu Công của tôi.',
            }
        period_params = self._tp_resolve_period_params(args, today)
        state_filter = str(args.get('state_filter') or '').strip()
        if state_filter:
            period_params['state'] = state_filter
        data = Day.tp_mine(period_params)
        all_ds = Day._tp_mine_dataset(company, employee, period_params)
        rows = all_ds['filtered_rows'] if state_filter else all_ds['all_rows']

        # Build explicit non-judgmental breakdown strictly from backend states
        attention_rows = []
        day_details = []
        for row in rows:
            entry = {
                'date': row['date_display'],
                'weekday': row['weekday_full'],
                'in': row['in'] or '',
                'out': row['out'] or '',
                'status': row['status_label'],
                'state_code': row['state'],
                'late_minutes': row['late'],
                'lock_state': 'Đã chốt' if row['lock_state'] == 'locked' else 'Đang mở',
                'updated_at': row['updated_at'] or '',
                'note': row['conflict_note'] or row['leave_note'] or '',
                'requests': [
                    f"{req['name']} ({req['state_label']}, {req['requested_in']}–{req['requested_out']})"
                    for req in row.get('requests', [])
                ],
            }
            if row['state'] in ('missing', 'review') or row.get('conflict_note'):
                attention_rows.append(entry)
            if len(day_details) < 35:
                day_details.append(entry)

        late_info = data.get('late') or {}
        source_strip = data.get('source') or {}
        cit = self._tp_make_citation(
            'tp_hr_attendance.action_mine',
            f"Mở Công của tôi ({data.get('range_display')})",
            subtitle=f"{profile['employee'].name} · {data.get('range_display')}",
            params={'mode': data.get('mode'), 'from': data.get('start'), 'to': data.get('end')},
        )
        if cit:
            citations_bag.append(cit)

        return {
            'has_employee': True,
            'employee_name': employee.name,
            'employee_code': employee.tp_employee_code or '',
            'range_display': data.get('range_display'),
            'today': today.strftime('%d/%m/%Y'),
            'summary': data.get('summary') or {},
            'late_source': {
                'state': late_info.get('state'),
                'count': late_info.get('count'),
                'minutes': late_info.get('minutes'),
                'text': late_info.get('text') or '',
                'source': late_info.get('source') or '',
                'note': late_info.get('note') or '',
            },
            'absent_source': data.get('absent') or {},
            'updated_at': source_strip.get('updated_at') or '',
            'data_covered_to': source_strip.get('data_to') or source_strip.get('latest_date') or '',
            'attention_days': attention_rows[:25],
            'days': day_details,
            'rules_note': (
                'Thiếu giờ vào hoặc ra không bị tính là vắng; ngày chưa đồng bộ nguồn (Chưa có dữ liệu) không bị tính là vắng; '
                'ngày nghỉ theo lịch (Chủ nhật/ngày nghỉ) hoặc ngày tương lai không bị tính là vắng.'
            ),
        }

    @api.model
    def _tp_overview_with_dept_breakdown(self, Day, ov_params):
        """Load attendance overview plus complete unpaginated department breakdown."""
        ov = Day.tp_overview(ov_params)
        all_ov_rows = list(ov.get('rows') or [])
        total_pages = int(ov.get('page_count') or 1)
        for pg in range(2, min(total_pages + 1, 15)):
            pg_ov = Day.tp_overview(dict(ov_params, page=pg))
            all_ov_rows.extend(pg_ov.get('rows') or [])
        dept_map = {}
        for row in all_ov_rows:
            dname = row.get('department') or 'Chưa khai báo phòng'
            slot = dept_map.setdefault(dname, {'department': dname, 'people_ids': set(), 'attention': 0, 'missing': 0, 'review': 0})
            slot['people_ids'].add(row.get('employee_id'))
            st = row.get('state')
            if st in ('missing', 'review'):
                slot['attention'] += 1
            if st == 'missing':
                slot['missing'] += 1
            elif st == 'review':
                slot['review'] += 1
        dept_breakdown = [
            {
                'department': item['department'],
                'people': len(item['people_ids']),
                'attention': item['attention'],
                'missing': item['missing'],
                'review': item['review'],
            }
            for item in sorted(dept_map.values(), key=lambda v: (-v['attention'], v['department']))
        ][:15]
        return ov, dept_breakdown

    @api.model
    def _tp_exec_attendance_issues(self, args, profile, today, company, citations_bag, alias_registry):
        Day = self.env['tp.hr.attendance.day']
        Day.check_access('read')
        period_params = self._tp_resolve_overview_params(args, today, default_period='month')
        if not profile['can_attendance_all']:
            # Regular employee: strictly return OWN issues & OWN pending corrections only
            own_res = self._tp_exec_my_attendance({'period': period_params.get('mode'), 'date_from': period_params.get('from'), 'date_to': period_params.get('to'), 'state_filter': 'attention'}, profile, today, company, citations_bag, alias_registry)
            Correction = self.env['tp.hr.attendance.correction']
            own_pending = Correction.search([
                ('company_id', '=', company.id),
                ('employee_id.user_id', '=', profile['user'].id),
                ('state', 'in', ('submitted', 'returned', 'draft')),
            ], limit=10)
            return {
                'scope': 'self_only',
                'notice': 'Tài khoản hiện tại chỉ xem được ngày công cần kiểm tra và đề nghị của chính mình.',
                'own_attention_days': own_res.get('attention_days', []) if own_res.get('has_employee') else [],
                'own_pending_corrections': [
                    {'name': r.name, 'work_date': r.work_date.strftime('%d/%m/%Y'), 'state': r.state, 'requested_in': clock_label(r.requested_in), 'requested_out': clock_label(r.requested_out)}
                    for r in own_pending
                ],
                'updated_at': own_res.get('updated_at', ''),
            }

        dept_id = self._tp_find_department_id(args, company)
        ov_params = dict(period_params, status='attention', page=1, page_size=100)
        if dept_id:
            ov_params['department_id'] = dept_id
        ov, dept_breakdown = self._tp_overview_with_dept_breakdown(Day, ov_params)
        kpis = ov.get('kpis') or {}
        source_strip = ov.get('source') or {}

        # Collect pending corrections within company/department respecting ACL
        Correction = self.env['tp.hr.attendance.correction']
        corr_domain = [('company_id', '=', company.id), ('state', '=', 'submitted')]
        if dept_id:
            corr_domain.append(('department_id', '=', dept_id))
        pending_corrs = Correction.search(corr_domain, limit=25, order='submitted_at asc, id asc') if Correction.has_access('read') else Correction.browse()

        # ENTI unmapped & sync interruption details (Processor / HR_MANAGER / Admin only)
        unmapped_count = 0
        suggested_count = 0
        unmapped_samples = []
        Mapping = self.env['tp.hr.attendance.enti.mapping']
        if Mapping.has_access('read'):
            unmapped_count = Mapping.search_count([('company_id', '=', company.id), ('state', '=', 'unmapped')])
            suggested_count = Mapping.search_count([('company_id', '=', company.id), ('state', '=', 'suggested')])
            for m in Mapping.search([('company_id', '=', company.id), ('state', 'in', ('unmapped', 'suggested'))], limit=15):
                unmapped_samples.append({
                    'id': m.id,
                    'machine_code': m.ma_nv or '',
                    'machine_name': m.ten_nv or '',
                    'state': 'Chờ xác nhận ghép' if m.state == 'suggested' else 'Chưa ghép nhân viên',
                    'reason': m.match_reason or 'Chưa có căn cứ ghép rõ ràng',
                })

        sync_interruptions = []
        SyncLog = self.env['tp.hr.attendance.enti.sync.log']
        if SyncLog.has_access('read'):
            errs = SyncLog.search([('company_id', '=', company.id), ('state', '=', 'error')], limit=5, order='id desc')
            for log in errs:
                sync_interruptions.append({
                    'time': fields.Datetime.context_timestamp(self.with_context(tz=DEFAULT_TZ), log.create_date).strftime('%d/%m/%Y %H:%M') if log.create_date else '',
                    'message': str(log.message or 'Đồng bộ bị gián đoạn')[:180],
                })

        # Anonymize employee names into P001.. before returning multi-person rows to LLM
        issue_items = []
        for row in (ov.get('rows') or [])[:30]:
            emp_name = row.get('name') or row.get('employee_name') or ''
            emp_code = row.get('code') or row.get('employee_code') or ''
            alias = alias_registry.register(row.get('employee_id'), emp_name, emp_code)
            issue_items.append({
                'person': alias,
                'department': row.get('department') or '',
                'date': row.get('day_label') or row.get('date_display') or row.get('date'),
                'in': row.get('in') or '',
                'out': row.get('out') or '',
                'status': row.get('state_label') or row.get('state'),
                'basis': row.get('conflict_note') or ('Có giờ vào, thiếu giờ ra' if row.get('in') and not row.get('out') else 'Có giờ ra, thiếu giờ vào' if row.get('out') and not row.get('in') else 'Cần đối chiếu nguồn chấm công'),
            })

        pending_corr_items = []
        for c in pending_corrs:
            alias = alias_registry.register(c.employee_id.id, c.employee_name or c.employee_id.name, c.employee_code or '')
            pending_corr_items.append({
                'name': c.name,
                'person': alias,
                'work_date': c.work_date.strftime('%d/%m/%Y') if c.work_date else '',
                'requested_in': clock_label(c.requested_in),
                'requested_out': clock_label(c.requested_out),
            })

        for cit in (
            self._tp_make_citation('tp_hr_attendance.action_board', 'Mở Bảng chấm công', subtitle=ov.get('period_label') or ''),
            self._tp_make_citation('tp_hr_attendance.action_review', 'Mở Duyệt điều chỉnh công', subtitle=f'{len(pending_corrs)} phiếu chờ' if pending_corrs else ''),
            self._tp_make_citation('tp_hr_attendance.action_enti_mapping', 'Mở Đối chiếu hồ sơ máy chấm công') if (unmapped_count or suggested_count) else None,
            self._tp_make_citation('tp_hr_attendance.action_sources', 'Kiểm tra Nguồn chấm công & đồng bộ') if (sync_interruptions or source_strip.get('health') != 'ok') else None,
        ):
            if cit:
                citations_bag.append(cit)

        return {
            'scope': 'organization',
            'period_label': ov.get('period_label') or '',
            'updated_at': source_strip.get('updated_at') or '',
            'data_covered_to': source_strip.get('data_to') or source_strip.get('latest_date') or '',
            'source_health': source_strip.get('label') or '',
            'counts': {
                'missing_punch': int(kpis.get('missing') or 0),
                'review_needed': int(kpis.get('review') or 0),
                'no_source': int(kpis.get('no_source') or 0),
                'pending_corrections': len(pending_corrs),
                'unmapped_profiles': unmapped_count,
                'suggested_profiles': suggested_count,
            },
            'department_breakdown': dept_breakdown,
            'sample_issues': issue_items,
            'pending_corrections': pending_corr_items[:15],
            'unmapped_profiles': unmapped_samples,
            'sync_interruptions': sync_interruptions,
        }

    @api.model
    def _tp_exec_preview_correction(self, args, profile, today, company, citations_bag, _aliases):
        employee = profile['employee']
        if not employee:
            return {
                'ready': False,
                'error': 'Tài khoản của bạn chưa gắn hồ sơ nhân viên trong công ty hiện tại nên chưa thể soạn đề nghị điều chỉnh công.',
            }
        Correction = self.env['tp.hr.attendance.correction']
        Day = self.env['tp.hr.attendance.day']

        work_date = _parse_iso_date(args.get('work_date'))
        _in_f, in_str = _parse_hhmm(args.get('requested_in'))
        _out_f, out_str = _parse_hhmm(args.get('requested_out'))
        reason = str(args.get('reason') or '').strip()

        missing_fields = []
        if not work_date:
            missing_fields.append('Ngày công cần điều chỉnh')
        elif work_date > today:
            return {
                'ready': False,
                'error': f"Ngày {work_date:%d/%m/%Y} chưa đến (hiện tại là {today:%d/%m/%Y}); chỉ tạo đề nghị cho ngày đã phát sinh chấm công.",
            }

        current_in = ''
        current_out = ''
        current_status = ''
        period_locked = False
        existing_reqs = []
        if work_date:
            ds = Day._tp_mine_dataset(company, employee, {'mode': 'range', 'from': work_date.isoformat(), 'to': work_date.isoformat()})
            row = (ds.get('all_rows') or [{}])[0]
            current_in = row.get('in') or ''
            current_out = row.get('out') or ''
            current_status = row.get('status_label') or ''
            period_locked = row.get('lock_state') == 'locked'
            existing_reqs = row.get('requests') or []

            # Only reuse existing recorded punch if user confirmed/needs reference, NEVER fabricate new punch!
            if not in_str and not current_in:
                missing_fields.append('Giờ vào thực tế (HH:MM)')
            if not out_str and not current_out:
                missing_fields.append('Giờ ra thực tế (HH:MM)')
        else:
            if not in_str:
                missing_fields.append('Giờ vào thực tế (HH:MM)')
            if not out_str:
                missing_fields.append('Giờ ra thực tế (HH:MM)')

        if not reason:
            missing_fields.append('Lý do / giải trình')

        eff_in = in_str or current_in
        eff_out = out_str or current_out
        eff_in_f, _eff_in_txt = _parse_hhmm(eff_in)
        eff_out_f, _eff_out_txt = _parse_hhmm(eff_out)
        time_order_error = ''
        if eff_in_f is not None and eff_out_f is not None and eff_out_f <= eff_in_f:
            time_order_error = f'Giờ ra đề nghị ({eff_out}) phải sau giờ vào ({eff_in}) trong cùng ngày.'

        reviewers = Correction._tp_reviewers_for(company, employee.department_id, profile['user'])
        reviewer_names = [u.name for u in reviewers.sudo()[:6]]

        cit = self._tp_make_citation(
            'tp_hr_attendance.action_mine',
            'Mở Công của tôi',
            subtitle=f"{work_date:%d/%m/%Y}" if work_date else '',
        )
        if cit:
            citations_bag.append(cit)

        draft_card = {
            'kind': 'attendance_correction',
            'work_date': work_date.isoformat() if work_date else '',
            'work_date_display': f'{work_date:%d/%m/%Y}' if work_date else '',
            'current_in': current_in,
            'current_out': current_out,
            'current_status': current_status,
            'requested_in': eff_in,
            'requested_out': eff_out,
            'reason': reason,
            'period_locked': period_locked,
            'existing_requests': [
                f"{r['name']} ({r['state_label']})" for r in existing_reqs
            ],
            'has_reviewer': bool(reviewers),
            'reviewer_names': reviewer_names,
            'missing_fields': missing_fields,
            'time_order_error': time_order_error,
            'ready': bool(work_date and eff_in and eff_out and not time_order_error and reason),
        }
        return {
            'draft_card': draft_card,
            'requires_user_confirmation': True,
            'mutated': False,
        }

    @api.model
    def _tp_exec_employee_directory(self, args, profile, _today, company, citations_bag, _aliases):
        query = str(args.get('query') or '').strip()
        dept_name = str(args.get('department_name') or '').strip()
        dept_id = self._tp_find_department_id(args, company)

        is_hr_full = profile['can_hr_all']
        model_name = 'hr.employee' if is_hr_full else 'hr.employee.public'
        action_xmlid = 'tp_hr_workspace.action_employees' if is_hr_full else 'tp_hr_workspace.action_directory'
        Emp = self.env[model_name]
        Emp.check_access('read')

        limit = max(1, min(30, int(args.get('limit') or 15)))
        domain = [('company_id', '=', company.id)]
        if dept_id:
            domain.append(('department_id', 'child_of', dept_id))
        if query:
            domain = domain + [
                '|', '|',
                ('name', 'ilike', query),
                ('tp_employee_code', 'ilike', query),
                ('work_email', 'ilike', query),
            ]

        total_matches = Emp.search_count(domain)
        recs = Emp.search(domain, limit=limit, order='name asc, id asc')

        rows = []
        can_job_title = Emp._has_field_access(Emp._fields['job_title'], 'read') if 'job_title' in Emp._fields else False
        can_work_email = Emp._has_field_access(Emp._fields['work_email'], 'read') if 'work_email' in Emp._fields else False
        can_work_phone = Emp._has_field_access(Emp._fields['work_phone'], 'read') if 'work_phone' in Emp._fields else False
        for emp in recs:
            row = {
                'id': emp.id,
                'name': emp.name or '',
                'code': emp.tp_employee_code or '',
                'department': emp.department_id.name if emp.department_id else '',
                'job_title': (emp.job_title if can_job_title else '') or (emp.job_id.name if emp.job_id else ''),
                'work_email': emp.work_email or '' if can_work_email else '',
                'work_phone': emp.work_phone or '' if can_work_phone else '',
            }
            if is_hr_full and Emp._has_field_access(Emp._fields['tp_account_status'], 'read'):
                row['account_status'] = dict(Emp._fields['tp_account_status'].selection).get(emp.tp_account_status, '')
            rows.append(row)
            if len(citations_bag) < 6 and (query or len(recs) <= 5):
                cit = self._tp_make_citation(
                    action_xmlid,
                    f"Hồ sơ: {emp.name}" + (f" ({emp.tp_employee_code})" if emp.tp_employee_code else ''),
                    res_model=model_name,
                    res_id=emp.id,
                    subtitle=' · '.join(p for p in (row['department'], row['job_title']) if p),
                )
                if cit:
                    citations_bag.append(cit)

        dept_heads = []
        if dept_id or dept_name:
            dept_dom = [('company_id', 'in', [company.id, False])]
            if dept_id:
                dept_dom.append(('id', '=', dept_id))
            elif dept_name:
                dept_dom.append(('name', 'ilike', dept_name))
            for dept in self.env['hr.department'].search(dept_dom, limit=10):
                head_info = resolve_department_head(self.env, dept, company=company)
                dept_heads.append({
                    'department_name': dept.name,
                    'head_state': head_info['state'],
                    'head_name': head_info['user'].name if head_info['user'] else '',
                    'message': head_info['message'] or '',
                })

        if not citations_bag:
            cit = self._tp_make_citation(action_xmlid, 'Mở Danh sách nhân viên')
            if cit:
                citations_bag.append(cit)

        return {
            'access_level': 'hr_full' if is_hr_full else 'public_directory',
            'total_matches': total_matches,
            'disambiguation_needed': total_matches > 1 and bool(query),
            'employees': rows,
            'department_heads': dept_heads,
        }

    @api.model
    def _tp_exec_profile_completeness(self, args, profile, today, company, citations_bag, alias_registry):
        scope = str(args.get('scope') or 'company').strip().lower()
        if not profile['can_hr_all']:
            if scope == 'self' and profile['employee']:
                # Only own public/self profile completeness summary
                emp_self = self.env['tp.hr.workspace'].tp_get_my_profile() if hasattr(self.env['tp.hr.workspace'], 'tp_get_my_profile') else {}
                cit = self._tp_make_citation('tp_hr_workspace.action_my_profile', 'Mở Hồ sơ cá nhân')
                if cit:
                    citations_bag.append(cit)
                return {
                    'allowed': True,
                    'scope': 'self_only',
                    'employee_name': profile['employee'].name,
                    'missing_basic': profile['employee'].sudo().tp_missing_basic or '',
                    'has_profile_payload': bool(emp_self),
                }
            return {
                'allowed': False,
                'error': 'Chỉ nhân sự (HR) hoặc Quản trị hệ thống mới được phép rà soát hồ sơ thiếu thông tin, tình trạng tài khoản và hợp đồng của nhân viên khác.',
            }

        Emp = self.env['hr.employee']
        Emp.check_access('read')
        base_dom = [('company_id', '=', company.id)]
        dept_id = self._tp_find_department_id(args, company)
        if dept_id:
            base_dom.append(('department_id', 'child_of', dept_id))

        missing_dom = base_dom + Emp._tp_missing_domain()
        total = Emp.search_count(base_dom)
        missing_count = Emp.search_count(missing_dom)
        missing_recs = Emp.search(missing_dom, limit=25, order='name asc')

        missing_rows = []
        for emp in missing_recs:
            alias = alias_registry.register(emp.id, emp.name, emp.tp_employee_code or '')
            missing_rows.append({
                'person': alias,
                'department': emp.department_id.name if emp.department_id else '',
                'missing': emp.tp_missing_basic or 'Thiếu thông tin cơ bản',
            })

        acc_counts = {}
        if Emp._has_field_access(Emp._fields['tp_account_status'], 'read'):
            for state_key in ('active', 'disabled', 'unlinked'):
                acc_counts[state_key] = Emp.search_count(base_dom + [('tp_account_status', '=', state_key)])

        # Department head consistency check across active departments
        dept_problems = []
        for dept in self.env['hr.department'].search([('company_id', 'in', [company.id, False])], limit=40):
            info = resolve_department_head(self.env, dept, company=company)
            if info['state'] != 'ok':
                dept_problems.append({
                    'department': dept.name,
                    'state': info['state'],
                    'message': info['message'],
                })

        # Contract expiry ONLY when caller explicitly supplied number of days!
        expiring_contracts = []
        exp_days = args.get('contract_expiring_within_days')
        if exp_days is not None:
            try:
                days_int = max(1, min(365, int(exp_days)))
            except (TypeError, ValueError):
                days_int = None
            if days_int is not None:
                deadline = today + timedelta(days=days_int)
                Ver = self.env['hr.version']
                if Ver.has_access('read') and Ver._has_field_access(Ver._fields['contract_date_end'], 'read'):
                    vers = Ver.search([
                        ('company_id', '=', company.id),
                        ('contract_date_end', '>=', today),
                        ('contract_date_end', '<=', deadline),
                    ], limit=20, order='contract_date_end asc')
                    for v in vers:
                        alias = alias_registry.register(v.employee_id.id, v.employee_id.name, v.employee_id.tp_employee_code or '')
                        expiring_contracts.append({
                            'person': alias,
                            'end_date': v.contract_date_end.strftime('%d/%m/%Y'),
                            'kind': 'Hợp đồng / Phiên bản hồ sơ',
                        })
                Doc = self.env['tp.hr.contract.document']
                if Doc.has_access('read') and Doc._has_field_access(Doc._fields['service_end'], 'read'):
                    docs = Doc.search([
                        ('company_id', '=', company.id),
                        ('service_end', '>=', today),
                        ('service_end', '<=', deadline),
                    ], limit=20, order='service_end asc')
                    for d in docs:
                        alias = alias_registry.register(d.employee_id.id, d.employee_id.name, d.employee_id.tp_employee_code or '')
                        expiring_contracts.append({
                            'person': alias,
                            'end_date': d.service_end.strftime('%d/%m/%Y'),
                            'kind': d.number or d.name or 'Hồ sơ thuê khoán',
                        })

        for cit in (
            self._tp_make_citation('tp_hr_workspace.action_missing', f'Mở Hồ sơ cần bổ sung ({missing_count})') if missing_count else None,
            self._tp_make_citation('tp_hr_workspace.action_employees', 'Mở Danh sách nhân viên'),
            self._tp_make_citation('tp_hr_workspace.action_departments', 'Kiểm tra Phòng ban') if dept_problems else None,
            self._tp_make_citation('tp_hr_workspace.action_contract_documents', 'Mở Hồ sơ hợp đồng') if expiring_contracts else None,
        ):
            if cit:
                citations_bag.append(cit)

        return {
            'allowed': True,
            'scope': 'organization',
            'total_employees': total,
            'missing_basic_count': missing_count,
            'complete_basic_count': max(0, total - missing_count),
            'account_status_counts': acc_counts,
            'missing_samples': missing_rows,
            'department_head_issues': dept_problems[:15],
            'expiring_contracts': expiring_contracts,
            'contract_window_days': exp_days,
        }

    @api.model
    def _tp_exec_attendance_summary(self, args, profile, today, company, citations_bag, _aliases):
        Day = self.env['tp.hr.attendance.day']
        Day.check_access('read')
        period_params = self._tp_resolve_overview_params(args, today, default_period='month')
        dept_id = self._tp_find_department_id(args, company)
        ov_params = dict(period_params, status='attention', page=1, page_size=100)
        if dept_id:
            ov_params['department_id'] = dept_id
        ov, dept_breakdown = self._tp_overview_with_dept_breakdown(Day, ov_params)
        kpis = ov.get('kpis') or {}
        source_strip = ov.get('source') or {}

        cit = self._tp_make_citation(
            'tp_hr_attendance.action_dashboard',
            f"Mở Tổng quan chấm công ({ov.get('period_label')})",
            subtitle=source_strip.get('updated_at') or '',
        )
        if cit:
            citations_bag.append(cit)

        return {
            'period_label': ov.get('period_label') or '',
            'total_people_in_scope': kpis.get('people') or 0,
            'person_days': kpis.get('person_days') or 0,
            'unit': kpis.get('unit') or 'người',
            'has_in': kpis.get('has_in') or 0,
            'has_out': kpis.get('has_out') or 0,
            'working': kpis.get('working') or 0,
            'attention': kpis.get('attention') or 0,
            'missing_punch': kpis.get('missing') or 0,
            'review_needed': kpis.get('review') or 0,
            'no_punch': kpis.get('no_punch') or 0,
            'no_source': kpis.get('no_source') or 0,
            'late': kpis.get('late') or {},
            'absent': kpis.get('absent') or {},
            'leave': kpis.get('leave'),
            'status_groups': (ov.get('groups') or {}).get('counts') or {},
            'department_breakdown': dept_breakdown,
            'updated_at': source_strip.get('updated_at') or '',
            'data_covered_to': source_strip.get('data_to') or source_strip.get('latest_date') or '',
        }

    @api.model
    def _tp_exec_pending_requests(self, args, profile, _today, company, citations_bag, alias_registry):
        limit = max(1, min(30, int(args.get('limit') or 15)))
        Correction = self.env['tp.hr.attendance.correction']
        own_corrs = []
        review_corrs = []
        if Correction.has_access('read'):
            own_recs = Correction.search([
                ('company_id', '=', company.id),
                ('employee_id.user_id', '=', profile['user'].id),
                ('state', 'in', ('draft', 'submitted', 'returned')),
            ], limit=limit, order='id desc')
            own_corrs = [
                {
                    'name': r.name,
                    'work_date': r.work_date.strftime('%d/%m/%Y') if r.work_date else '',
                    'state': r.state,
                    'requested_in': clock_label(r.requested_in),
                    'requested_out': clock_label(r.requested_out),
                }
                for r in own_recs
            ]
            if profile['is_admin']:
                rev_recs = Correction.search([
                    ('company_id', '=', company.id),
                    ('state', '=', 'submitted'),
                    ('employee_id.user_id', '!=', profile['user'].id),
                ], limit=limit, order='submitted_at asc, id asc')
                for r in rev_recs:
                    alias = alias_registry.register(r.employee_id.id, r.employee_name or r.employee_id.name, r.employee_code or '')
                    review_corrs.append({
                        'name': r.name,
                        'person': alias,
                        'work_date': r.work_date.strftime('%d/%m/%Y') if r.work_date else '',
                        'requested_in': clock_label(r.requested_in),
                        'requested_out': clock_label(r.requested_out),
                    })

        req_to_approve = []
        req_mine = []
        req_to_execute = []
        if 'tp.request' in self.env:
            Req = self.env['tp.request']
            if Req.has_access('read'):
                for rec in Req.search(Req._tp_mode_domain('to_approve'), limit=limit, order='id asc'):
                    req_to_approve.append({'id': rec.id, 'code': rec.name or '', 'title': rec.title or rec.request_type_id.name or '', 'state': rec.state})
                for rec in Req.search(Req._tp_mode_domain('to_execute'), limit=limit, order='id asc'):
                    req_to_execute.append({'id': rec.id, 'code': rec.name or '', 'title': rec.title or rec.request_type_id.name or '', 'state': rec.state})
                for rec in Req.search(Req._tp_mode_domain('mine'), limit=limit, order='id desc'):
                    req_mine.append({'id': rec.id, 'code': rec.name or '', 'title': rec.title or rec.request_type_id.name or '', 'state': rec.state})

        for cit in (
            self._tp_make_citation('tp_hr_attendance.action_review', f'Duyệt điều chỉnh công ({len(review_corrs)})') if review_corrs else None,
            self._tp_make_citation('tp_hr_attendance.action_my_requests', 'Đề nghị điều chỉnh công của tôi') if own_corrs else None,
            self._tp_make_citation('tp_request.action_to_approve', f'Đề nghị chờ tôi duyệt ({len(req_to_approve)})') if req_to_approve else None,
            self._tp_make_citation('tp_request.action_to_execute', f'Đề nghị chờ thực hiện ({len(req_to_execute)})') if req_to_execute else None,
            self._tp_make_citation('tp_request.action_mine', 'Đề nghị của tôi') if req_mine else None,
        ):
            if cit:
                citations_bag.append(cit)

        return {
            'own_attendance_corrections': own_corrs,
            'pending_attendance_corrections_to_approve': review_corrs,
            'requests_to_approve': req_to_approve,
            'requests_to_execute': req_to_execute,
            'my_requests': req_mine,
        }
