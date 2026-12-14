"""Single backend entry point for DATA-ADMIN-001 (preview → execute) and its native wizard.

Every public method re-checks the live System-Admin capability for every company touched, inside
the same transaction as the change (concurrent revoke is serialized by the delegation lock). Client
values are only ids, a whitelisted model name, an operation, a reason and an idempotency key.
"""
import json
import re
import uuid
from html import escape

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .adapters import FORBIDDEN_MODELS, adapter_catalog, get_adapter_class
from .common import (
    INCLUDE_TRASHED,
    MAX_BATCH,
    OPERATION_LABELS,
    PURGE_CONFIRM_TEXT,
    can_manage,
    clean_reason,
    data_admin,
    digest,
    require_manage,
)

KEY_RE = re.compile(r'^[0-9a-f]{32}$')


class DataAdminService(models.AbstractModel):
    _name = 'tp.data.admin'
    _description = 'Dịch vụ quản trị dữ liệu (thùng rác, khôi phục, xóa vĩnh viễn)'

    # ------------------------------------------------------------------ helpers
    @api.model
    def _tp_adapter(self, res_model):
        if not isinstance(res_model, str) or res_model in FORBIDDEN_MODELS:
            raise AccessError(self.env._('Loại dữ liệu này nằm ngoài phạm vi quản trị dữ liệu (tài khoản, quyền, bảo mật, '
                                         'cấu hình hệ thống và nhật ký quản trị luôn được bảo vệ).'))
        klass = get_adapter_class(res_model)
        if not klass or res_model not in self.env:
            raise AccessError(self.env._('Loại dữ liệu "%(model)s" chưa được áp dụng quản trị dữ liệu.', model=res_model))
        return klass(self.env)

    @api.model
    def _tp_ids(self, res_ids):
        if not isinstance(res_ids, (list, tuple)) or not res_ids:
            raise UserError(self.env._('Chọn ít nhất một bản ghi.'))
        ids = []
        for value in res_ids:
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise UserError(self.env._('Danh sách bản ghi không hợp lệ.'))
            ids.append(value)
        ids = list(dict.fromkeys(ids))
        if len(ids) > MAX_BATCH:
            raise UserError(self.env._('Mỗi lần thao tác tối đa %(n)s bản ghi.', n=MAX_BATCH))
        return ids

    @api.model
    def _tp_resolve(self, res_model, res_ids, operation):
        """Return (adapter, records, entries) for an operation, after the capability check."""
        if operation not in OPERATION_LABELS:
            raise UserError(self.env._('Thao tác không hợp lệ.'))
        ids = self._tp_ids(res_ids)
        Trash = self.env['tp.data.trash'].sudo()
        if res_model == 'tp.data.trash':
            if operation not in ('restore', 'purge'):
                raise UserError(self.env._('Từ Thùng rác chỉ được Khôi phục hoặc Xóa vĩnh viễn.'))
            entries = Trash.browse(ids).exists()
            if len(entries) != len(ids):
                raise UserError(self.env._('Một số dòng thùng rác không còn tồn tại; tải lại danh sách.'))
            models_ = set(entries.mapped('res_model'))
            if len(models_) != 1:
                raise UserError(self.env._('Chọn các dòng cùng một loại dữ liệu cho mỗi lần thao tác.'))
            adapter = self._tp_adapter(models_.pop())
            require_manage(self.env, entries.company_id or self.env.company)
            records = adapter.browse(entries.mapped('res_id')) if adapter.mechanism != 'clear_day' else adapter.browse([])
            return adapter, records, entries
        adapter = self._tp_adapter(res_model)
        records = adapter.browse(ids)
        if len(records) != len(ids):
            raise UserError(self.env._('Một số bản ghi không còn tồn tại; tải lại danh sách.'))
        companies = self.env['res.company'].browse({adapter.company(rec).id for rec in records})
        require_manage(self.env, companies)
        if operation == 'restore':
            entries = Trash.search([('res_model', '=', res_model), ('res_id', 'in', ids), ('state', '=', 'trashed')])
            if len(entries) != len(ids):
                raise UserError(self.env._('Chỉ khôi phục được bản ghi đang nằm trong thùng rác.'))
            return adapter, records, entries
        entries = Trash.search([('res_model', '=', res_model), ('res_id', 'in', ids), ('state', '=', 'trashed')])
        return adapter, records, entries

    @api.model
    def _tp_options(self, adapter, options):
        options = dict(options or {})
        clean = {}
        if adapter.model == 'tp.meeting.room' and options.get('target_room_id'):
            room = self.env['tp.meeting.room'].sudo().browse(int(options['target_room_id'])).exists()
            if not room:
                raise UserError(self.env._('Phòng thay thế không còn tồn tại.'))
            require_manage(self.env, room.company_id)
            clean['target_room'] = room
        return clean

    @api.model
    def _tp_digest(self, adapter, records, entries, operation):
        return digest({
            'op': operation, 'model': adapter.model,
            'records': [adapter.signature(rec) for rec in records.sorted('id')],
            'entries': [(e.id, e.state, e.version) for e in entries.sorted('id')],
        })

    @api.model
    def _tp_rows(self, adapter, records, entries):
        rows = []
        if entries and adapter.mechanism == 'clear_day':
            for entry in entries:
                rows.append({'id': entry.res_id, 'code': entry.res_code or '', 'name': entry.res_name or '',
                             'company': entry.company_id.display_name or ''})
            return rows
        for rec in records:
            rows.append({'id': rec.id, 'code': adapter.code(rec), 'name': adapter.name(rec),
                         'company': adapter.company(rec).display_name or ''})
        return rows

    @api.model
    def _tp_blockers(self, adapter, records, entries, operation, options):
        out = []
        if operation == 'trash':
            if not adapter.can_trash:
                out.append(self.env._('Loại dữ liệu này không hỗ trợ đưa vào thùng rác.'))
            for rec in records:
                if adapter.is_trashed(rec) or any(e.res_id == rec.id for e in entries):
                    out.append(self.env._('%(name)s đã nằm trong thùng rác.', name=adapter.name(rec)))
                out.extend(adapter.trash_blockers(rec))
        elif operation == 'restore':
            if not adapter.can_restore:
                out.append(self.env._('Loại dữ liệu này không hỗ trợ khôi phục.'))
            for entry in entries:
                if entry.state != 'trashed':
                    out.append(self.env._('%(name)s không còn ở thùng rác (trạng thái: %(state)s).', name=entry.display_label,
                                          state=dict(entry._fields['state'].selection)[entry.state]))
                    continue
                rec = records.filtered(lambda r, e=entry: r.id == e.res_id)
                if adapter.mechanism != 'clear_day' and not rec:
                    out.append(self.env._('%(name)s: bản ghi gốc không còn; không khôi phục được.', name=entry.display_label))
                    continue
                out.extend(adapter.restore_blockers(rec, entry))
        elif operation == 'purge':
            if not adapter.can_purge:
                out.extend(adapter.purge_blockers(records[:1], options) or [self.env._('Loại dữ liệu này không hỗ trợ xóa vĩnh viễn.')])
            else:
                for entry in entries.filtered(lambda e: e.state != 'trashed'):
                    out.append(self.env._('%(name)s đã được xử lý (trạng thái: %(state)s).', name=entry.display_label,
                                          state=dict(entry._fields['state'].selection)[entry.state]))
                for rec in records:
                    out.extend(adapter.purge_blockers(rec, options))
        elif operation == 'note':
            if not adapter.can_note:
                out.append(self.env._('Loại dữ liệu này không có ghi chú quản trị.'))
        return list(dict.fromkeys(out))

    # ------------------------------------------------------------------ public API
    @api.model
    def tp_capabilities(self):
        return {
            'can_manage': can_manage(self.env, self.env.companies),
            'purge_confirm_text': PURGE_CONFIRM_TEXT,
            'models': [{'model': m, 'label': label, 'module': module} for m, label, module in adapter_catalog()],
        }

    @api.model
    def tp_preview(self, res_model, res_ids, operation, options=None):
        adapter, records, entries = self._tp_resolve(res_model, res_ids, operation)
        opts = self._tp_options(adapter, options)
        if operation == 'restore' and adapter.mechanism == 'clear_day':
            impacts = adapter.restore_impacts(entries)
        else:
            impacts = adapter.impacts(records, operation, opts)
        return {
            'operation': operation,
            'operation_label': OPERATION_LABELS[operation],
            'model': adapter.model,
            'model_label': adapter.label,
            'module_label': adapter.module,
            'count': len(entries) if (adapter.mechanism == 'clear_day' and operation == 'restore') else len(records),
            'rows': self._tp_rows(adapter, records, entries),
            'companies': sorted({r['company'] for r in self._tp_rows(adapter, records, entries)}),
            'impacts': impacts,
            'blockers': self._tp_blockers(adapter, records, entries, operation, opts),
            'requires_confirm_text': operation == 'purge',
            'confirm_text': PURGE_CONFIRM_TEXT if operation == 'purge' else '',
            'digest': self._tp_digest(adapter, records, entries, operation),
        }

    @api.model
    def tp_execute(self, res_model, res_ids, operation, reason, confirm_text='', expected_digest=False,
                   operation_key=False, options=None):
        if operation_key and (not isinstance(operation_key, str) or not KEY_RE.match(operation_key)):
            raise UserError(self.env._('Mã thao tác không hợp lệ.'))
        if operation_key:
            done = self.env['tp.data.admin.log'].sudo().search([
                ('operation_key', '=', operation_key), ('actor_id', '=', self.env.uid), ('result', 'in', ('ok', 'noop'))], limit=1)
            if done:
                # Retry / double click: the first call already committed this exact operation.
                require_manage(self.env, done.company_id or self.env.company)
                return {'ok': True, 'replayed': True, 'count': done.record_count, 'message': done.message or ''}
        try:
            return self._tp_execute(res_model, res_ids, operation, reason, confirm_text, expected_digest,
                                    operation_key, options)
        except (AccessError, UserError) as error:
            self.env['tp.data.admin.log']._tp_failure(
                operation, res_model if isinstance(res_model, str) else '', res_ids if isinstance(res_ids, list) else [],
                reason if isinstance(reason, str) else '', str(error.args[0] if error.args else error), operation_key)
            raise

    @api.model
    def _tp_execute(self, res_model, res_ids, operation, reason, confirm_text, expected_digest, operation_key, options):
        adapter, records, entries = self._tp_resolve(res_model, res_ids, operation)
        reason = clean_reason(self.env, reason)
        opts = self._tp_options(adapter, options)
        if operation == 'purge' and (confirm_text or '').strip() != PURGE_CONFIRM_TEXT:
            raise UserError(self.env._('Gõ chính xác "%(text)s" để xác nhận xóa vĩnh viễn.', text=PURGE_CONFIRM_TEXT))
        # Serialize concurrent admins on the same rows, and attendance with the automatic sync.
        adapter.lock(records)
        if entries:
            self.env.cr.execute('SELECT id FROM tp_thung_rac_du_lieu WHERE id IN %s FOR UPDATE NOWAIT', [tuple(entries.ids)])
            entries.invalidate_recordset()
        if expected_digest and expected_digest != self._tp_digest(adapter, records, entries, operation):
            raise UserError(self.env._('Dữ liệu đã thay đổi sau khi bạn xem trước (có thể người khác vừa thao tác); '
                                       'đóng hộp thoại, tải lại và xem trước lần nữa.'))
        blockers = self._tp_blockers(adapter, records, entries, operation, opts)
        if blockers:
            raise UserError('\n'.join(blockers))
        # Before the handler: purge and "clear_day" trash remove the rows being described.
        companies = {adapter.company(rec).id for rec in records} | set(entries.company_id.ids)
        handler = getattr(self, f'_tp_do_{operation}')
        detail = handler(adapter, records, entries, reason, opts) or {}
        count = len(entries) if (adapter.mechanism == 'clear_day' and operation == 'restore') else len(records)
        message = self.env._('%(op)s %(n)s bản ghi "%(kind)s".', op=OPERATION_LABELS[operation], n=count, kind=adapter.label)
        data_admin(self.env['tp.data.admin.log']).create({
            'actor_id': self.env.uid,
            'actor_tier': self.env['tp.data.admin.log']._tp_actor_tier(),
            'operation': 'undo_day' if (operation == 'restore' and adapter.mechanism == 'clear_day') else operation,
            'res_model': adapter.model,
            'model_label': adapter.label,
            'res_ids': json.dumps(records.ids or entries.mapped('res_id')),
            'record_count': count,
            'company_id': min(companies) if companies else self.env.company.id,
            'reason': reason,
            'result': 'ok',
            'message': message,
            'operation_key': operation_key or False,
            'detail': detail,
        })
        return {'ok': True, 'replayed': False, 'count': count, 'message': message, 'detail': detail}

    # ------------------------------------------------------------------ handlers
    def _tp_entry_vals(self, adapter, rec, reason, impact, extra=None):
        # Read everything from the record first: some mechanisms (clear_day) delete the summary row.
        extra = extra or {}
        return {
            'res_model': adapter.model,
            'res_id': extra.get('res_id') or rec.id,
            'model_label': adapter.label,
            'module_label': adapter.module,
            'res_code': adapter.code(rec)[:200],
            'res_name': adapter.name(rec)[:500],
            'company_id': adapter.company(rec).id,
            'mechanism': adapter.mechanism,
            'deleted_by_id': self.env.uid,
            'deleted_at': fields.Datetime.now(),
            'reason': reason,
            'impact': impact,
            'detail': dict(extra.get('detail') or {}, record_id=rec.id, model=adapter.model),
        }

    def _tp_do_trash(self, adapter, records, entries, reason, opts):
        impact = '\n'.join(adapter.impacts(records, 'trash', opts))
        snapshot = {rec.id: self._tp_entry_vals(adapter, rec, reason, impact) for rec in records}
        per_record = adapter.do_trash(records, reason) or {}
        Trash = data_admin(self.env['tp.data.trash'])
        created = Trash.browse()
        for rec_id, vals in snapshot.items():
            extra = per_record.get(rec_id) or {}
            if extra.get('res_id'):
                vals['res_id'] = extra['res_id']
            vals['detail'] = dict(extra.get('detail') or {}, **vals['detail'])
            created |= Trash.create(vals)
        return {'trash_ids': created.ids}

    def _tp_do_restore(self, adapter, records, entries, reason, opts):
        now = fields.Datetime.now()
        result = {}
        if adapter.mechanism == 'clear_day':
            for entry in entries:
                result[entry.id] = adapter.undo(entry, reason)
        else:
            adapter.do_restore(records, entries)
        for entry in entries:
            data_admin(entry).write({'state': 'restored', 'restored_by_id': self.env.uid, 'restored_at': now,
                                     'restore_reason': reason, 'version': entry.version + 1})
        return {'restored_entry_ids': entries.ids, 'undo': result}

    def _tp_do_purge(self, adapter, records, entries, reason, opts):
        now = fields.Datetime.now()
        impact = '\n'.join(adapter.impacts(records, 'purge', opts))
        Trash = data_admin(self.env['tp.data.trash'])
        by_res = {entry.res_id: entry for entry in entries}
        snapshot = [{'id': rec.id, 'code': adapter.code(rec), 'name': adapter.name(rec),
                     'company_id': adapter.company(rec).id} for rec in records]
        missing = records.filtered(lambda r: r.id not in by_res)
        for rec in missing:
            by_res[rec.id] = Trash.create(dict(self._tp_entry_vals(adapter, rec, reason, impact), mechanism='direct'))
        for entry in entries.filtered(lambda e: e.res_id not in records.ids):
            # The source row is already gone (e.g. cascaded with its parent): close the entry, nothing to delete.
            data_admin(entry).write({
                'state': 'purged', 'purged_by_id': self.env.uid, 'purged_at': now, 'purge_reason': reason,
                'version': entry.version + 1, 'detail': dict(entry.detail or {}, already_missing=True),
            })
        with self.env.cr.savepoint():
            preserved = adapter.do_purge(records, reason, opts) or {} if records else {}
        for snap in snapshot:
            entry = by_res[snap['id']]
            data_admin(entry).write({
                'state': 'purged', 'purged_by_id': self.env.uid, 'purged_at': now, 'purge_reason': reason,
                'preserved_ref': preserved.get(snap['id']) or False, 'version': entry.version + 1,
                'detail': dict(entry.detail or {}, purged_snapshot=snap),
            })
        return {'purged': snapshot, 'preserved': preserved}

    def _tp_do_note(self, adapter, records, entries, reason, opts):
        adapter.apply_note(records, reason)
        return {'note_record_ids': records.ids}

    # ------------------------------------------------------------------ attendance screens
    @api.model
    def _tp_record_day_deletion(self, res, reason):
        """A day deleted from the attendance dashboard also gets a trash entry (keyed by its tombstone)."""
        tomb = self.env['tp.hr.attendance.correction'].sudo().browse(res['id']).exists()
        if not tomb:
            return
        Trash = data_admin(self.env['tp.data.trash'])
        if Trash.search_count([('res_model', '=', 'tp.hr.attendance.day'), ('res_id', '=', tomb.id), ('state', '=', 'trashed')]):
            return
        Trash.create({
            'res_model': 'tp.hr.attendance.day', 'res_id': tomb.id, 'model_label': 'Công ngày', 'module_label': 'Chấm công',
            'res_code': tomb.employee_code or '', 'res_name': f"{tomb.employee_name or ''} · {tomb.work_date.strftime('%d/%m/%Y')}",
            'company_id': tomb.company_id.id, 'mechanism': 'clear_day', 'deleted_by_id': self.env.uid,
            'deleted_at': fields.Datetime.now(), 'reason': reason,
            'impact': 'Xóa công ngày từ màn hình chấm công (phiếu xóa công giữ ngày đã xóa không bị đồng bộ tự động khôi phục).',
            'detail': {'tombstone_id': tomb.id, 'tombstone_name': tomb.name, 'employee_id': tomb.employee_id.id,
                       'work_date': tomb.work_date.isoformat(), 'source': 'attendance_dashboard'},
        })


class DataAdminWizard(models.TransientModel):
    _name = 'tp.data.admin.wizard'
    _table = 'tp_tam_quan_tri_du_lieu'
    _description = 'Xem trước và xác nhận thao tác quản trị dữ liệu'

    operation = fields.Selection(list(OPERATION_LABELS.items()), 'Thao tác', required=True, readonly=True)
    res_model = fields.Char('Mã loại dữ liệu', required=True, readonly=True)
    res_ids_json = fields.Char('Bản ghi', required=True, readonly=True)
    model_label = fields.Char('Loại dữ liệu', readonly=True)
    record_count = fields.Integer('Số bản ghi', readonly=True)
    preview_html = fields.Html('Xem trước', readonly=True, sanitize=False)
    blocked = fields.Boolean('Có điểm chặn', readonly=True)
    expected_digest = fields.Char(readonly=True)
    operation_key = fields.Char(readonly=True, default=lambda self: uuid.uuid4().hex)
    reason = fields.Text('Lý do')
    confirm_text = fields.Char('Gõ "XÓA VĨNH VIỄN" để xác nhận')
    is_purge = fields.Boolean(compute='_compute_flags')
    is_room = fields.Boolean(compute='_compute_flags')
    target_room_id = fields.Many2one('tp.meeting.room', 'Phòng thay thế (chuyển liên kết)')

    @api.depends('operation', 'res_model')
    def _compute_flags(self):
        for wiz in self:
            wiz.is_purge = wiz.operation == 'purge'
            entries_model = wiz.res_model
            if wiz.res_model == 'tp.data.trash' and wiz.res_ids_json:
                first = self.env['tp.data.trash'].sudo().browse(json.loads(wiz.res_ids_json)[:1])
                entries_model = first.res_model
            wiz.is_room = wiz.is_purge and entries_model == 'tp.meeting.room'

    @api.model
    def tp_open(self, res_model, res_ids, operation):
        Service = self.env['tp.data.admin']
        preview = Service.tp_preview(res_model, list(res_ids), operation)
        wizard = self.create({
            'operation': operation, 'res_model': res_model, 'res_ids_json': json.dumps(list(res_ids)),
            'model_label': preview['model_label'], 'record_count': preview['count'],
            'preview_html': self._tp_render(preview), 'blocked': bool(preview['blockers']),
            'expected_digest': preview['digest'],
        })
        return {
            'type': 'ir.actions.act_window', 'name': f"{preview['operation_label']} — {preview['model_label']}",
            'res_model': self._name, 'res_id': wizard.id, 'view_mode': 'form', 'views': [[False, 'form']],
            'target': 'new', 'context': {'dialog_size': 'large'},
        }

    @api.model
    def _tp_render(self, preview):
        def lis(items):
            return ''.join(f'<li>{escape(str(i))}</li>' for i in items)
        rows = ''.join(
            f"<tr><td>{escape(str(r['id']))}</td><td>{escape(r['code'])}</td><td>{escape(r['name'])}</td>"
            f"<td>{escape(r['company'])}</td></tr>" for r in preview['rows'][:50])
        more = len(preview['rows']) - 50
        html = [
            f"<p><b>{escape(preview['operation_label'])}</b> · {escape(preview['module_label'])} · "
            f"{escape(preview['model_label'])} · <b>{preview['count']}</b> bản ghi · Công ty: "
            f"{escape(', '.join(preview['companies']))}</p>",
            '<table class="table table-sm o_tp_data_admin_rows"><thead><tr><th>ID</th><th>Mã</th><th>Bản ghi</th>'
            f'<th>Công ty</th></tr></thead><tbody>{rows}</tbody></table>',
        ]
        if more > 0:
            html.append(f'<p class="text-muted">… và {more} bản ghi khác.</p>')
        if preview['impacts']:
            html.append(f'<div class="alert alert-info" role="status"><b>Ảnh hưởng</b><ul>{lis(preview["impacts"])}</ul></div>')
        if preview['blockers']:
            html.append('<div class="alert alert-danger" role="alert"><b>Không thể thực hiện — cần xử lý trước</b>'
                        f'<ul>{lis(preview["blockers"])}</ul></div>')
        if preview['requires_confirm_text']:
            html.append('<div class="alert alert-warning" role="alert">Xóa vĩnh viễn <b>không thể khôi phục</b>. '
                        f'Gõ chính xác <code>{escape(preview["confirm_text"])}</code> và nhập lý do.</div>')
        return Markup(''.join(html))

    def _tp_payload(self):
        self.ensure_one()
        return json.loads(self.res_ids_json or '[]')

    def action_refresh(self):
        self.ensure_one()
        preview = self.env['tp.data.admin'].tp_preview(self.res_model, self._tp_payload(), self.operation,
                                                      {'target_room_id': self.target_room_id.id})
        self.write({'preview_html': self._tp_render(preview), 'blocked': bool(preview['blockers']),
                    'expected_digest': preview['digest'], 'record_count': preview['count']})
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form',
                'views': [[False, 'form']], 'target': 'new', 'context': {'dialog_size': 'large'}}

    def action_confirm(self):
        self.ensure_one()
        if self.create_uid.id != self.env.uid:
            raise AccessError(self.env._('Hộp thoại này thuộc người dùng khác.'))
        result = self.env['tp.data.admin'].tp_execute(
            self.res_model, self._tp_payload(), self.operation, self.reason,
            confirm_text=self.confirm_text or '', expected_digest=self.expected_digest,
            operation_key=self.operation_key, options={'target_room_id': self.target_room_id.id},
        )
        return self._tp_notify(result['message'], 'success', reload=True)

    @api.model
    def _tp_notify(self, message, kind='info', reload=False):
        action = {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'message': message, 'type': kind, 'sticky': False},
        }
        if reload:
            action['params']['next'] = {'type': 'ir.actions.client', 'tag': 'soft_reload'}
        return action


__all__ = ['DataAdminService', 'DataAdminWizard', 'INCLUDE_TRASHED']
