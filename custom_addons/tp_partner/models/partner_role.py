from odoo import api, fields, models
from odoo.exceptions import UserError

# Codes of the default roles (data/partner_data.xml). Sidebar lists and dashboard cards use them.
ROLE_CUSTOMER = "customer"
ROLE_INVESTOR = "investor"
ROLE_GENERAL_CONTRACTOR = "general_contractor"
ROLE_CONSORTIUM = "consortium"
ROLE_SUBCONTRACTOR = "subcontractor"
ROLE_SUPPLIER = "supplier"
ROLE_CONSULTANT = "consultant"
# Business filter for the "Đối tác" (collaborating partners) group (CRM-003 §4.2).
PARTNER_GROUP_ROLES = (ROLE_GENERAL_CONTRACTOR, ROLE_CONSORTIUM, ROLE_SUPPLIER, ROLE_CONSULTANT)
DEFAULT_ROLE_CODES = (
    ROLE_CUSTOMER,
    ROLE_INVESTOR,
    ROLE_GENERAL_CONTRACTOR,
    ROLE_CONSORTIUM,
    ROLE_SUBCONTRACTOR,
    ROLE_SUPPLIER,
    ROLE_CONSULTANT,
)


class PartnerRole(models.Model):
    _name = "tp.partner.role"
    _table = "tp_vai_tro_doi_tac"
    _description = "Vai trò đối tác"
    _order = "sequence, id"

    name = fields.Char("Vai trò", required=True, translate=True)
    code = fields.Char("Mã", required=True, help="Mã kỹ thuật ổn định, dùng cho danh sách và tổng quan.")
    color = fields.Integer("Màu chip", default=0)
    sequence = fields.Integer(default=10)
    description = fields.Char("Mô tả")
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint("UNIQUE(code)", "Mã vai trò đã tồn tại.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("code"):
                vals["code"] = vals["code"].strip().lower()
        return super().create(vals_list)

    def write(self, vals):
        if "code" in vals and any(r.code in DEFAULT_ROLE_CODES and r.code != vals["code"] for r in self):
            raise UserError(self.env._("Không đổi mã của vai trò mặc định; có thể đổi tên hoặc lưu trữ."))
        return super().write(vals)
