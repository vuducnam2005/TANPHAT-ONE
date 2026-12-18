"""Read-only historical archive model for legacy ENTI employee image records.

ENTI cloud image sync has been permanently retired and replaced by direct device
face management (``tp.hr.attendance.face.profile``). This model preserves the
exact ``tp_anh_nhan_vien_may_cham_cong`` table columns and historical rows with
ZERO outbound ENTI cloud calls and ZERO automatic avatar writes.
"""
from odoo import api, fields, models

from .attendance_common import deny_direct, is_internal

MAPPING_STATES = [
    ("mapped", "Đã xác định nhân viên"),
    ("unmapped", "Chưa xác định nhân viên"),
]
IMAGE_STATES = [
    ("pending", "Chờ đồng bộ / Chưa xác định nhân viên"),
    ("downloaded", "Đã đồng bộ"),
    ("unchanged", "Không thay đổi"),
    ("failed", "Lỗi tải ảnh"),
    ("no_image", "Chưa có ảnh"),
]
IMAGE_SOURCES = [
    ("none", "Chưa có ảnh"),
    ("base64", "Base64 (lịch sử ENTI)"),
    ("url", "URL (lịch sử ENTI)"),
]


class AttendanceEntiEmployeeImage(models.Model):
    """Historical archive of legacy ENTI image sync metadata (read-only after ENTI retirement)."""

    _name = "tp.hr.attendance.enti.employee.image"
    _table = "tp_anh_nhan_vien_may_cham_cong"
    _description = "Lịch sử ảnh hồ sơ ENTI (đã ngừng đồng bộ)"
    _order = "id desc"
    _check_company_auto = True

    source_id = fields.Many2one(
        "tp.hr.attendance.source",
        "Nguồn lịch sử",
        required=True,
        ondelete="restrict",
        index=True,
    )
    company_id = fields.Many2one(
        related="source_id.company_id",
        store=True,
        string="Công ty",
        index=True,
    )
    key_nv = fields.Char("Khóa nhân viên trên máy chấm công", required=True, index=True, readonly=True)
    ma_nv = fields.Char("Mã NV trên máy chấm công", index=True, readonly=True)
    ten_nv = fields.Char("Họ tên trên máy chấm công", index=True, readonly=True)
    ten_bp = fields.Char("Bộ phận trên máy chấm công", readonly=True)

    employee_id = fields.Many2one(
        "hr.employee",
        "Nhân viên Odoo",
        check_company=True,
        index=True,
        ondelete="set null",
        readonly=True,
    )
    employee_code = fields.Char("Mã nhân viên Odoo", related="employee_id.tp_employee_code", readonly=True)
    department_id = fields.Many2one(
        "hr.department",
        "Phòng ban",
        related="employee_id.department_id",
        store=True,
        readonly=True,
        index=True,
    )

    image_field = fields.Char("Trường ảnh từ máy chấm công", readonly=True)
    image_source = fields.Selection(IMAGE_SOURCES, "Loại nguồn ảnh", default="none", readonly=True)
    image_url = fields.Char(
        "URL / Nguồn ảnh lịch sử",
        readonly=True,
        groups="base.group_no_one",
    )
    image_hash = fields.Char("Mã băm ảnh (SHA-256)", readonly=True, index=True)
    applied_odoo_hash = fields.Char("Mã băm ảnh đã lưu Odoo", readonly=True)
    image_mime = fields.Char("Định dạng MIME", readonly=True)
    image_size = fields.Integer("Dung lượng (bytes)", readonly=True)

    enti_image_1920 = fields.Image("Ảnh lịch sử ENTI", max_width=1920, max_height=1920, attachment=True, readonly=True)
    enti_image_128 = fields.Image("Ảnh lịch sử ENTI (nhỏ)", related="enti_image_1920", max_width=128, max_height=128, readonly=True)

    last_seen_at = fields.Datetime("Lần thấy gần nhất", readonly=True)
    downloaded_at = fields.Datetime("Thời điểm tải ảnh", readonly=True)
    mapping_state = fields.Selection(MAPPING_STATES, "Trạng thái đối chiếu", default="unmapped", readonly=True, index=True)
    state = fields.Selection(IMAGE_STATES, "Trạng thái đồng bộ ảnh", default="pending", required=True, index=True)
    error_message = fields.Text("Chi tiết / Thông báo lỗi", readonly=True)
    raw_metadata_json = fields.Text(
        "Metadata hồ sơ máy chấm công (JSON)",
        readonly=True,
        groups="base.group_no_one",
    )

    _source_key_unique = models.Constraint(
        "UNIQUE(source_id, key_nv)",
        "Bản ghi ảnh lịch sử ENTI đã tồn tại cho nhân viên này.",
    )

    def _check_direct_guard(self):
        if not self.env.su and not is_internal(self):
            deny_direct(self)

    @api.model_create_multi
    def create(self, vals_list):
        self._check_direct_guard()
        return super().create(vals_list)

    def write(self, vals):
        self._check_direct_guard()
        return super().write(vals)

    def unlink(self):
        self._check_direct_guard()
        return super().unlink()
