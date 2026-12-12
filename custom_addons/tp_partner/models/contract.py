from odoo import api, fields, models


class TpContract(models.Model):
    _inherit = "tp.contract"

    tp_partner_value = fields.Monetary(
        "Giá trị hợp đồng", compute="_compute_tp_partner_value", compute_sudo=False,
        help="Giá trị đã xác nhận của phiên bản đang hiệu lực; trống khi chưa đủ hoặc bạn không có quyền tài chính.",
    )

    @api.depends_context("uid")
    def _compute_tp_partner_value(self):
        Partner = self.env["res.partner"]
        values = Partner._tp_contract_values(self) if Partner._tp_user_can_read_finance() else {}
        for contract in self:
            contract.tp_partner_value = float(values.get(contract.id, 0))
