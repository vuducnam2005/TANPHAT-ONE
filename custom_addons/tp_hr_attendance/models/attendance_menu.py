"""Menu visibility for HR-ATTENDANCE-001: processing entries follow the real capability, not a job title."""
from odoo import models

from .attendance_common import HR_MANAGER, is_correction_admin, is_original_admin

# Management and configuration menus shown in full to Original Admin (nothing hidden),
# while keeping them off the sidebar for other roles unless explicitly granted below.
ORIGINAL_ADMIN_ONLY_MENUS = (
    'tp_hr_attendance.menu_import',
    'tp_hr_attendance.menu_sources',
    'tp_hr_attendance.menu_enti_mapping',
    'tp_hr_attendance.menu_enti_config',
    'tp_hr_attendance.menu_enti_logs',
    'tp_hr_attendance.menu_admin_enti_images',
    'tp_hr_attendance.menu_admin_events',
    'tp_hr_attendance.menu_admin_logs',
    'tp_hr_attendance.menu_admin_import_lines',
    'tp_hr_attendance.menu_admin_late',
    'tp_hr_attendance.menu_admin_file_matrix',
    'tp_hr_attendance.menu_admin_source_records',
    'tp_hr_attendance.menu_admin_rules',
    'tp_hr_attendance.menu_admin_codes',
    'tp_hr_attendance.menu_admin_assignments',
)

ADMIN_FOLDERS = (
    'tp_hr_attendance.menu_group_attendance_admin',
    'tp_hr_attendance.menu_group_attendance_config',
)

# menu xmlid -> capability for non-Original-Admin users.
# HR manager sees review/periods (read-only oversight); actions still check rights.
# "review" = the correction queue: only admins approve (Original + live delegated, CHG-20261119-012); assignments do not open it.
GATED = {
    'tp_hr_attendance.menu_review': 'review',
    'tp_hr_attendance.menu_periods': 'lock',
}


class IrUiMenuAttendance(models.Model):
    _inherit = 'ir.ui.menu'

    def _visible_menu_ids(self, debug=False):
        ids = set(super()._visible_menu_ids(debug))
        companies = self.env.companies or self.env.user.company_ids
        orig_admin = any(is_original_admin(self.env, company) for company in companies)
        if not orig_admin:
            for xmlid in ORIGINAL_ADMIN_ONLY_MENUS:
                menu = self.env.ref(xmlid, raise_if_not_found=False)
                if menu:
                    ids.discard(menu.id)
            manager = self.env.user.has_group(HR_MANAGER)
            for xmlid, capability in GATED.items():
                menu = self.env.ref(xmlid, raise_if_not_found=False)
                if not menu or menu.id not in ids:
                    continue
                if manager:
                    continue
                if capability == 'review':
                    allowed = any(is_correction_admin(self.env, company) for company in companies)
                else:
                    # Lock needs an active lock assignment in one of the user's companies.
                    allowed = bool(self.env['tp.hr.attendance.assignment'].sudo().search_count([
                        ('user_id', '=', self.env.uid), ('active', '=', True), (f'can_{capability}', '=', True),
                        ('company_id', 'in', companies.ids)]))
                if not allowed:
                    ids.discard(menu.id)
        # Empty admin/config folders disappear when gating leaves them without a visible child.
        for folder_xmlid in ADMIN_FOLDERS:
            folder = self.env.ref(folder_xmlid, raise_if_not_found=False)
            if folder and folder.id in ids:
                children = self.sudo().with_context(active_test=True).search([('parent_id', '=', folder.id)]).ids
                if not ids & set(children):
                    ids.discard(folder.id)
        return frozenset(ids)
