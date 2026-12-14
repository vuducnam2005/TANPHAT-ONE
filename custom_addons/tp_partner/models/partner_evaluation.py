from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .partner_role import ROLE_SUBCONTRACTOR

# A selection (not an integer) so an unanswered criterion is caught as "required" in the dialog itself.
SCORES = [("1", "1 · Kém"), ("2", "2 · Yếu"), ("3", "3 · Đạt"), ("4", "4 · Tốt"), ("5", "5 · Rất tốt")]
CRITERIA = (
    ("score_quality", "Chất lượng"),
    ("score_schedule", "Tiến độ"),
    ("score_safety", "An toàn"),
    ("score_cooperation", "Hợp tác"),
)


class PartnerEvaluation(models.Model):
    """CRM-002 P2: subcontractor evaluation, 1–5 per criterion.

    Q1: leaders / admins create and edit; directory editors (KH-KD) read; other users see nothing.
    The partner keeps the average of its evaluations (``tp_evaluation_score``).
    """

    _name = "tp.partner.evaluation"
    _table = "tp_danh_gia_nha_thau_phu"
    _description = "Đánh giá nhà thầu phụ"
    _order = "date desc, id desc"
    _rec_name = "partner_id"

    partner_id = fields.Many2one(
        "res.partner", string="Nhà thầu phụ", required=True, ondelete="cascade", index=True,
        domain=[("tp_partner_code", "!=", False), ("parent_id", "=", False),
                ("tp_partner_role_ids.code", "=", ROLE_SUBCONTRACTOR)],
    )
    project_id = fields.Many2one("project.project", string="Dự án", ondelete="set null", index=True)
    date = fields.Date("Ngày đánh giá", required=True, default=fields.Date.context_today)
    evaluator_id = fields.Many2one(
        "res.users", string="Người đánh giá", required=True, readonly=True, ondelete="restrict",
        default=lambda self: self.env.user,
    )
    score_quality = fields.Selection(SCORES, string="Chất lượng", required=True)
    score_schedule = fields.Selection(SCORES, string="Tiến độ", required=True)
    score_safety = fields.Selection(SCORES, string="An toàn", required=True)
    score_cooperation = fields.Selection(SCORES, string="Hợp tác", required=True)
    score = fields.Float("Điểm trung bình", digits=(3, 2), compute="_compute_score", store=True, aggregator="avg")
    # P3 report measures: each criterion as a number, averaged in pivot / graph.
    value_quality = fields.Float("Điểm chất lượng", digits=(3, 2), compute="_compute_score", store=True, aggregator="avg")
    value_schedule = fields.Float("Điểm tiến độ", digits=(3, 2), compute="_compute_score", store=True, aggregator="avg")
    value_safety = fields.Float("Điểm an toàn", digits=(3, 2), compute="_compute_score", store=True, aggregator="avg")
    value_cooperation = fields.Float("Điểm hợp tác", digits=(3, 2), compute="_compute_score", store=True, aggregator="avg")
    comment = fields.Text("Nhận xét")

    @api.depends(*(name for name, _label in CRITERIA))
    def _compute_score(self):
        for evaluation in self:
            values = [int(evaluation[name]) for name, _label in CRITERIA if evaluation[name]]
            evaluation.score = sum(values) / len(CRITERIA) if len(values) == len(CRITERIA) else 0.0
            for name, _label in CRITERIA:
                evaluation["value_" + name.removeprefix("score_")] = float(evaluation[name] or 0)

    @api.constrains("partner_id")
    def _check_partner(self):
        for evaluation in self:
            partner = evaluation.partner_id.sudo()
            if not partner.tp_in_directory or ROLE_SUBCONTRACTOR not in partner.tp_partner_role_ids.mapped("code"):
                raise ValidationError(self.env._(
                    "%(name)s chưa có vai trò Nhà thầu phụ trong danh bạ; chỉ đánh giá nhà thầu phụ.",
                    name=partner.display_name))
