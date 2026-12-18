"""Menu visibility for HR-ATTENDANCE-001: processing entries follow real backend capabilities."""
from odoo import models

from .attendance_common import (
    HR_MANAGER,
    can_manage_face_data,
    is_correction_admin,
    is_original_admin,
)

# Technical / gateway administration menus reserved strictly to System Admin / Supreme Admin.
ORIGINAL_ADMIN_ONLY_MENUS = (
    'tp_hr_attendance.menu_sources',
    'tp_hr_attendance.menu_admin_events',
    'tp_hr_attendance.menu_admin_source_records',
    'tp_hr_attendance.menu_admin_rules',
)

# Face Data tab is visible to ALL THREE admin tiers: Supreme Admin, System Admin, and Delegated/Granted Admin.
FACE_ADMIN_MENUS = (
    'tp_hr_attendance.menu_face_data',
)

ADMIN_FOLDERS = (
    'tp_hr_attendance.menu_group_attendance_admin',
    'tp_hr_attendance.menu_group_attendance_config',
)

GATED = {
    'tp_hr_attendance.menu_review': 'review',
}


class IrUiMenuAttendance(models.Model):
    _inherit = 'ir.ui.menu'

    def _visible_menu_ids(self, debug=False):
        ids = set(super()._visible_menu_ids(debug))
        companies = self.env.companies or self.env.user.company_ids
        orig_admin = any(is_original_admin(self.env, company) for company in companies)
        face_admin = any(can_manage_face_data(self.env, company) for company in companies)

        if not face_admin:
            for xmlid in FACE_ADMIN_MENUS:
                menu = self.env.ref(xmlid, raise_if_not_found=False)
                if menu:
                    ids.discard(menu.id)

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

        for folder_xmlid in ADMIN_FOLDERS:
            folder = self.env.ref(folder_xmlid, raise_if_not_found=False)
            if folder and folder.id in ids:
                children = self.sudo().with_context(active_test=True).search([('parent_id', '=', folder.id)]).ids
                if not ids & set(children):
                    ids.discard(folder.id)
        return frozenset(ids)
