from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain

DOCUMENT_TYPES = [
    ("business_license", "Đăng ký doanh nghiệp / giấy phép kinh doanh"),
    ("construction_capability", "Chứng chỉ năng lực hoạt động xây dựng"),
    ("iso", "Chứng chỉ ISO / hệ thống chất lượng"),
    ("capability_profile", "Hồ sơ năng lực"),
    ("insurance", "Bảo hiểm"),
    ("safety", "An toàn lao động"),
    ("other", "Khác"),
]
# CRM-002 §8: reminders and the dashboard warn 30 days before expiry.
EXPIRY_WARNING_DAYS = 30
EXPIRY_STATES = [
    ("valid", "Còn hạn"),
    ("expiring", "Sắp hết hạn"),
    ("expired", "Đã hết hạn"),
    ("no_expiry", "Không thời hạn"),
]


class PartnerDocument(models.Model):
    _name = "tp.partner.document"
    _table = "tp_tai_lieu_nang_luc_doi_tac"
    _description = "Tài liệu năng lực của đối tác"
    _order = "expiry_date asc nulls last, id desc"
    _rec_name = "display_label"

    partner_id = fields.Many2one(
        "res.partner", string="Đối tác", required=True, ondelete="cascade", index=True,
        domain="[('tp_partner_code', '!=', False), ('parent_id', '=', False)]",
    )
    doc_type = fields.Selection(DOCUMENT_TYPES, string="Loại tài liệu", required=True)
    number = fields.Char("Số hiệu")
    issue_date = fields.Date("Ngày cấp")
    expiry_date = fields.Date("Ngày hết hạn", index=True)
    attachment = fields.Binary("Tệp đính kèm", attachment=True)
    attachment_name = fields.Char("Tên tệp")
    note = fields.Char("Ghi chú")
    active = fields.Boolean(default=True)
    display_label = fields.Char(compute="_compute_display_label")
    expiry_state = fields.Selection(
        EXPIRY_STATES, string="Tình trạng hạn", compute="_compute_expiry", search="_search_expiry_state",
    )
    days_left = fields.Integer("Số ngày còn lại", compute="_compute_expiry")
    reminder_expiry_date = fields.Date(
        "Đã nhắc cho ngày hết hạn", readonly=True, copy=False,
        help="Ngày hết hạn đã được nhắc; đổi ngày hết hạn thì cron nhắc lại.",
    )

    @api.depends("doc_type", "number")
    def _compute_display_label(self):
        labels = dict(DOCUMENT_TYPES)
        for doc in self:
            label = labels.get(doc.doc_type, "")
            doc.display_label = f"{label} {doc.number}".strip() if doc.number else label

    @api.constrains("issue_date", "expiry_date")
    def _check_dates(self):
        for doc in self:
            if doc.issue_date and doc.expiry_date and doc.expiry_date < doc.issue_date:
                raise ValidationError(self.env._("Ngày hết hạn phải sau ngày cấp."))

    @api.depends("expiry_date")
    @api.depends_context("tz")
    def _compute_expiry(self):
        today = fields.Date.context_today(self)
        for doc in self:
            if not doc.expiry_date:
                doc.expiry_state, doc.days_left = "no_expiry", 0
                continue
            left = (doc.expiry_date - today).days
            doc.days_left = left
            doc.expiry_state = "expired" if left < 0 else "expiring" if left <= EXPIRY_WARNING_DAYS else "valid"

    @api.model
    def _expiry_domain(self, state):
        today = fields.Date.context_today(self)
        limit = today + timedelta(days=EXPIRY_WARNING_DAYS)
        return {
            "expired": Domain([("expiry_date", "!=", False), ("expiry_date", "<", today)]),
            "expiring": Domain([("expiry_date", ">=", today), ("expiry_date", "<=", limit)]),
            "valid": Domain([("expiry_date", ">", limit)]),
            "no_expiry": Domain("expiry_date", "=", False),
        }[state]

    def _search_expiry_state(self, operator, value):
        if operator not in ("in", "not in"):
            return NotImplemented
        domain = Domain.OR(self._expiry_domain(state) for state in value) if value else Domain.FALSE
        return domain if operator == "in" else ~domain

    # ------------------------------------------------------------------ reminder cron (CRM-002 P2)
    @api.model
    def _cron_expiry_reminder(self):
        """Schedule one to-do on the partner, for its owner, per document entering the 30-day window.

        Already-expired documents that were never reminded are included. A document is reminded
        once per expiry date; partners without an active internal owner wait until one is set.
        """
        today = fields.Date.context_today(self)
        limit = today + timedelta(days=EXPIRY_WARNING_DAYS)
        docs = self.search([
            ("expiry_date", "!=", False), ("expiry_date", "<=", limit),
            ("partner_id.active", "=", True), ("partner_id.tp_partner_code", "!=", False),
        ])
        labels = dict(DOCUMENT_TYPES)
        reminded = self.browse()
        for doc in docs.filtered(lambda d: d.reminder_expiry_date != d.expiry_date):
            owner = doc.partner_id.tp_owner_user_id
            if not owner.active or owner.share:
                continue
            state = "đã hết hạn" if doc.expiry_date < today else "sắp hết hạn"
            doc.partner_id.activity_schedule(
                "mail.mail_activity_data_todo",
                date_deadline=doc.expiry_date,
                summary=self.env._("Hồ sơ năng lực %(state)s: %(label)s", state=state, label=doc.display_label),
                note=self.env._(
                    "%(type)s %(number)s hết hạn ngày %(date)s. Đề nghị đối tác gửi bản mới và cập nhật tab Năng lực & tài liệu.",
                    type=labels.get(doc.doc_type, ""), number=doc.number or "",
                    date=doc.expiry_date.strftime("%d/%m/%Y")),
                user_id=owner.id,
            )
            doc.reminder_expiry_date = doc.expiry_date
            reminded |= doc
        return reminded
