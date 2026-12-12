"""CRM-002 P3: "Đối tác" card on the Home page (tp_web_home hook ``_tp_home_extra_cards``).

Shown to people who work the directory (KH-KD editors, leaders, admins). The figures are the
dashboard's KPI 1 (active partners) and KPI 5 (capability documents expiring within 30 days),
computed by the same method with the dashboard's default filters and the user's own rights.
"""
import logging

from odoo import api, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)


class ResUsersPartnerHome(models.Model):
    _inherit = "res.users"

    @api.model
    def _tp_home_extra_cards(self, user, company):
        cards = super()._tp_home_extra_cards(user, company)
        card = self._tp_home_kpi_partners(user)
        if card:
            cards.append({**card, "theme": "teal", "icon_name": "contact"})
        return cards

    @api.model
    def _tp_home_kpi_partners(self, user):
        Partner = self.env["res.partner"].sudo(False).with_user(user)
        if not Partner._tp_is_editor():
            return None
        base = {
            "key": "partners",
            "card_kind": "metric",
            "label": "Đối tác",
            "can_open": True,
            "drilldown": {"type": "client_action", "action_xmlid": "tp_partner.action_dashboard",
                          "menu_xmlid": "crm.crm_menu_root"},
        }
        try:
            summary = Partner._tp_dash_home_summary()
        except AccessError:
            return {**base, "status": "no_access", "status_text": "Không có quyền", "count": None,
                    "badge_text": "Không có quyền", "tooltip": "Tài khoản không đủ quyền đọc danh bạ đối tác.",
                    "can_open": False, "drilldown": None}
        except Exception:
            _logger.exception("TP Home: failed to compute partner KPI")
            return {**base, "status": "error", "status_text": "Không tải được", "count": None,
                    "badge_text": "Lỗi tải dữ liệu", "tooltip": "Không tải được số liệu đối tác. Vui lòng thử làm mới.",
                    "can_open": False, "drilldown": None}
        docs = summary["documents"]
        badge = f"{docs} hồ sơ năng lực sắp hết hạn" if docs else "Hồ sơ năng lực còn hạn"
        return {**base, "status": "ok", "count": summary["active"], "badge_text": badge,
                "badge_kind": "amber" if docs else "neutral", "documents": docs,
                "tooltip": f"{summary['active']} đối tác đang hợp tác · {badge.lower()}"}
