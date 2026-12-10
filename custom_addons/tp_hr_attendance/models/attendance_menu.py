"""Menu visibility for HR-ATTENDANCE-001: processing entries follow the real capability, not a job title."""
from odoo import models

from .attendance_common import HR_MANAGER, is_correction_admin, is_original_admin

# Management and configuration menus shown in full to Original Admin (nothing hidden),
# while keeping them off the sidebar for other roles.
ORIGINAL_ADMIN_ONLY_MENUS = (
    'tp_hr_attendance.menu_sources',
    'tp_hr_attendance.menu_enti_config',
    'tp_hr_attendance.menu_admin_enti_images',
    'tp_hr_attendance.menu_admin_events',
    'tp_hr_attendance.menu_admin_source_records',
    'tp_hr_attendance.menu_admin_rules',
)

ADMIN_FOLDERS = (
    'tp_hr_attendance.menu_group_attendance_admin',
    'tp_hr_attendance.menu_group_attendance_config',
)

# menu xmlid -> capability for non-Original-Admin users; actions still check rights.
# "review" = the correction queue: only admins approve (Original + live delegated, CHG-20261119-012).
GATED = {
    'tp_hr_attendance.menu_review': 'review',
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
            for xmlid in GATED:
                menu = self.env.ref(xmlid, raise_if_not_found=False)
                if not menu or menu.id not in ids or manager:
                    continue
                if not any(is_correction_admin(self.env, company) for company in companies):
                    ids.discard(menu.id)
        # Empty admin/config folders disappear when gating leaves them without a visible child.
        for folder_xmlid in ADMIN_FOLDERS:
            folder = self.env.ref(folder_xmlid, raise_if_not_found=False)
            if folder and folder.id in ids:
                children = self.sudo().with_context(active_test=True).search([('parent_id', '=', folder.id)]).ids
                if not ids & set(children):
                    ids.discard(folder.id)
        return frozenset(ids)
