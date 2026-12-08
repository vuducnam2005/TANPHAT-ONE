# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""PDF print & verification export for ``tp.request`` (ReportLab + bundled Roboto + QR, no wkhtmltopdf)."""

from io import BytesIO

from markupsafe import escape
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.fonts import addMapping
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from odoo import api, fields, models
from odoo.tools.misc import file_path

FONT = 'TpReqRoboto'
FONT_BOLD = 'TpReqRobotoBold'


def _register_fonts():
    names = pdfmetrics.getRegisteredFontNames()
    if FONT not in names:
        pdfmetrics.registerFont(TTFont(FONT, file_path('web/static/fonts/google/Roboto/Roboto-Regular.ttf')))
    if FONT_BOLD not in names:
        pdfmetrics.registerFont(TTFont(FONT_BOLD, file_path('web/static/fonts/google/Roboto/Roboto-Bold.ttf')))
    addMapping(FONT, 0, 0, FONT)
    addMapping(FONT, 1, 0, FONT_BOLD)


def _p(text, style):
    safe = str(escape(str(text if text not in (None, False) else '—'))).replace('\n', '<br/>')
    return Paragraph(safe, style)


def _money_vnd(val, sym='₫'):
    try:
        n = float(val or 0.0)
    except (TypeError, ValueError):
        n = 0.0
    return f'{n:,.0f} {sym}'.replace(',', '.')


def _qr_drawing(url_text, size_mm=24):
    widget = QrCodeWidget(url_text)
    bounds = widget.getBounds()
    w = max(bounds[2] - bounds[0], 1.0)
    h = max(bounds[3] - bounds[1], 1.0)
    size_pt = size_mm * mm
    d = Drawing(size_pt, size_pt, transform=[size_pt / w, 0, 0, size_pt / h, 0, 0])
    d.add(widget)
    return d


class TpRequestPdfRenderer(models.AbstractModel):
    _name = 'tp.request.pdf.renderer'
    _description = 'Trình xuất PDF phiếu đề nghị TPD Holding'

    @api.model
    def render_request_pdf(self, request_id, base_url=''):
        """Render a secure, watermarked internal PDF for a single ``tp.request`` respecting all caller ACLs."""
        Req = self.env['tp.request']
        rec = Req.browse(int(request_id or 0)).exists()
        if not rec:
            msg = 'Request not found'
            raise ValueError(msg)
        rec.check_access('read')

        # Build canonical ACL-redacted detail payload directly via tp_detail_data
        detail = Req.tp_detail_data(rec.id)
        _register_fonts()

        s_company = ParagraphStyle('tp_co', fontName=FONT_BOLD, fontSize=10, leading=13, textColor=colors.HexColor('#1E3A8A'))
        s_title = ParagraphStyle('tp_tt', fontName=FONT_BOLD, fontSize=14, leading=18, textColor=colors.HexColor('#0F172A'))
        s_sub = ParagraphStyle('tp_sb', fontName=FONT, fontSize=9, leading=12, textColor=colors.HexColor('#475569'))
        s_h2 = ParagraphStyle('tp_h2', fontName=FONT_BOLD, fontSize=10.5, leading=14, textColor=colors.HexColor('#0F172A'), spaceBefore=8, spaceAfter=4)
        s_lbl = ParagraphStyle('tp_lb', fontName=FONT_BOLD, fontSize=8.8, leading=12, textColor=colors.HexColor('#334155'))
        s_val = ParagraphStyle('tp_vl', fontName=FONT, fontSize=9, leading=12.5, textColor=colors.HexColor('#0F172A'))
        s_th = ParagraphStyle('tp_th', fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=colors.HexColor('#FFFFFF'))
        s_td = ParagraphStyle('tp_td', fontName=FONT, fontSize=8.3, leading=11.5, textColor=colors.HexColor('#0F172A'))
        s_foot = ParagraphStyle('tp_ft', fontName=FONT, fontSize=7.8, leading=10.5, alignment=TA_CENTER, textColor=colors.HexColor('#64748B'))
        s_right = ParagraphStyle('tp_rt', fontName=FONT, fontSize=8.5, leading=11.5, alignment=TA_RIGHT, textColor=colors.HexColor('#475569'))

        company_name = rec.company_id.sudo().name or 'TPD Holding'
        base = (base_url or '').rstrip('/')
        if not base:
            base = (self.env['ir.config_parameter'].sudo().get_param('web.base.url') or '').rstrip('/')
        ver = detail.get('content_version') or rec.content_version or 1
        qr_target = f'{base}/app/de-nghi/ho-so/{rec.id}?v={ver}'

        ir_http = self.env['ir.http']
        env_info = ir_http._tp_env_info() if hasattr(ir_http, '_tp_env_info') else {}
        is_dev_review = bool(env_info.get('is_dev_review'))

        watermark_text = ''
        if detail.get('approval_state') == 'invalidated':
            watermark_text = 'ĐÃ VÔ HIỆU LỰC'
        elif detail.get('approval_state') != 'approved':
            watermark_text = 'CHƯA PHÊ DUYỆT'
        if is_dev_review:
            watermark_text = f'{watermark_text} · BẢN THỬ DEV/REVIEW' if watermark_text else 'BẢN THỬ NGHIỆM DEV/REVIEW'

        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=14 * mm,
            rightMargin=14 * mm,
            topMargin=13 * mm,
            bottomMargin=16 * mm,
            title=f"{detail.get('code', '')} - {detail.get('title', '')}",
        )
        usable_w = A4[0] - 28 * mm

        def _decorate_page(canvas, _doc):
            canvas.saveState()
            if watermark_text:
                canvas.saveState()
                canvas.translate(A4[0] / 2.0, A4[1] / 2.0)
                canvas.rotate(38)
                canvas.setFillColor(colors.Color(0.84, 0.18, 0.18, alpha=0.14))
                canvas.setFont(FONT_BOLD, 42)
                canvas.drawCentredString(0, 0, watermark_text)
                canvas.restoreState()
            canvas.setFont(FONT, 7.5)
            canvas.setFillColor(colors.HexColor('#64748B'))
            canvas.drawString(14 * mm, 9 * mm, f'{detail.get("code", "")} · Phiên bản v{ver} · In lúc {fields.Datetime.now().strftime("%d/%m/%Y %H:%M UTC")}')
            canvas.drawRightString(A4[0] - 14 * mm, 9 * mm, f'Trang {canvas.getPageNumber()}')
            canvas.restoreState()

        story = []
        if is_dev_review:
            s_dev = ParagraphStyle(
                'tp_dev_notice',
                fontName=FONT_BOLD,
                fontSize=8.5,
                leading=12,
                alignment=TA_CENTER,
                textColor=colors.HexColor('#92400E'),
            )
            dev_tbl = Table([[_p('MÔI TRƯỜNG PHÁT TRIỂN / REVIEW — TÀI LIỆU XUẤT THỬ NGHIỆM (KHÔNG CÓ GIÁ TRỊ CHÍNH THỨC)', s_dev)]], colWidths=[usable_w])
            dev_tbl.setStyle(TableStyle([
                ('BOX', (0, 0), (-1, -1), 0.9, colors.HexColor('#D97706')),
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#FFFBEB')),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ]))
            story.append(dev_tbl)
            story.append(Spacer(1, 6))

        # 1. Header Banner + QR
        qr_box = _qr_drawing(qr_target, size_mm=23)
        head_tbl = Table(
            [[
                [
                    _p(company_name.upper(), s_company),
                    Spacer(1, 2),
                    _p('PHIẾU ĐỀ NGHỊ & PHÊ DUYỆT NỘI BỘ', s_title),
                    _p(f"Mã hồ sơ: {detail.get('code')} · Loại: {detail.get('type_name')} · Phiên bản nội dung: v{ver}", s_sub),
                    _p(f"Trạng thái: {detail.get('approval_state_label')} · Thực hiện: {detail.get('execution_state_label') or 'Không'}", s_sub),
                ],
                qr_box,
            ]],
            colWidths=[usable_w - 27 * mm, 27 * mm],
        )
        head_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#CBD5E1')),
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 7),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ]))
        story.append(head_tbl)
        story.append(Spacer(1, 6))

        # 2. General Metadata Table
        rq = detail.get('requester') or {}
        meta_rows = [
            [_p('Tiêu đề đề nghị', s_lbl), _p(detail.get('title'), s_val), _p('Độ ưu tiên', s_lbl), _p(detail.get('priority_label'), s_val)],
            [_p('Người đề nghị', s_lbl), _p(rq.get('name'), s_val), _p('Phòng ban', s_lbl), _p(rq.get('department_name') or '—', s_val)],
            [_p('Thời điểm gửi', s_lbl), _p(detail.get('submitted_at') or detail.get('created_at') or '—', s_val), _p('Thời hạn SLA', s_lbl), _p((detail.get('summary_4q') or {}).get('deadline') or '—', s_val)],
            [_p('Ngày cần xử lý', s_lbl), _p(detail.get('needed_date_display') or '—', s_val), _p('Dự án liên quan', s_lbl), _p(detail.get('project_display') or '—', s_val)],
        ]
        w_meta = [usable_w * 0.17, usable_w * 0.35, usable_w * 0.17, usable_w * 0.31]
        meta_tbl = Table(meta_rows, colWidths=w_meta)
        meta_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F1F5F9')),
            ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#F1F5F9')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(meta_tbl)

        # 3. Description & Domain Specific Details
        story.append(_p('I. Nội dung đề nghị & chi tiết nghiệp vụ', s_h2))
        detail_pairs = [('Nội dung / giải trình lý do', detail.get('description') or '—')]
        hkind = detail.get('handler_kind')
        if hkind == 'attendance_correction':
            att = detail.get('attendance') or {}
            detail_pairs.append(('Ngày công điều chỉnh', att.get('work_date_display') or '—'))
            detail_pairs.append(('Giờ vào / ra đề nghị', f"{att.get('requested_in') or '—'} / {att.get('requested_out') or '—'}"))
        elif hkind in ('leave_request', 'business_trip'):
            lt = detail.get('leave_trip') or {}
            if lt.get('leave_kind_label'):
                detail_pairs.append(('Loại nghỉ đăng ký', lt['leave_kind_label']))
            if lt.get('trip_destination'):
                detail_pairs.append(('Tuyến / địa điểm công tác', lt['trip_destination']))
            detail_pairs.append(('Thời gian áp dụng', f"{lt.get('date_from_display') or '—'} -> {lt.get('date_to_display') or '—'} ({lt.get('days_count') or 0} ngày)"))
        elif hkind.startswith('equipment_'):
            eq = detail.get('equipment') or {}
            if eq.get('equipment_name'):
                detail_pairs.append(('Thiết bị liên quan', eq['equipment_name']))
            if eq.get('category_name'):
                detail_pairs.append(('Danh mục thiết bị', eq['category_name']))
            if eq.get('desired_spec'):
                detail_pairs.append(('Yêu cầu kỹ thuật', eq['desired_spec']))
            if eq.get('issue_detail'):
                detail_pairs.append(('Mô tả sự cố', eq['issue_detail']))
            if eq.get('fulfilled_equipment_name'):
                detail_pairs.append(('Thiết bị đã bàn giao / đổi', eq['fulfilled_equipment_name']))

        for cf in (detail.get('custom_fields_view') or []):
            detail_pairs.append((cf.get('label') or cf.get('code'), cf.get('display') or '—'))

        body_rows = [[_p(k, s_lbl), _p(v, s_val)] for k, v in detail_pairs]
        body_tbl = Table(body_rows, colWidths=[usable_w * 0.28, usable_w * 0.72])
        body_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F8FAFC')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(body_tbl)

        # 4. 3-Layer Financial Summary (if relevant)
        exp = detail.get('expense') or {}
        if hkind == 'expense_advance' or detail.get('allow_approved_amount') or detail.get('approved_amount_set') or exp.get('settlement_state', 'not_applicable') != 'not_applicable':
            sym = exp.get('currency_symbol') or '₫'
            story.append(_p('II. Tóm tắt tài chính 3 lớp (Đề xuất -> Duyệt chi -> Thực chi)', s_h2))
            fin_rows = [
                [_p('Lớp 1 · Đề xuất', s_lbl), _p(_money_vnd(exp.get('requested_amount'), sym), s_val)],
                [
                    _p('Lớp 2 · Số tiền được duyệt', s_lbl),
                    _p(
                        f"{_money_vnd(exp.get('approved_amount'), sym)} (Chốt bởi {exp.get('approved_amount_by') or '—'} · {exp.get('approved_amount_at') or ''})"
                        if exp.get('approved_amount_set') else 'Chưa chốt số tiền duyệt',
                        s_val,
                    ),
                ],
                [
                    _p('Lớp 3 · Chứng từ thực chi', s_lbl),
                    _p(
                        f"{exp.get('settlement_state_label') or '—'}"
                        + (f" · Số chứng từ: {exp['voucher_ref']}" if exp.get('voucher_ref') else ''),
                        s_val,
                    ),
                ],
            ]
            if exp.get('beneficiary_note'):
                fin_rows.append([_p('Thông tin thụ hưởng', s_lbl), _p(exp['beneficiary_note'], s_val)])
            fin_tbl = Table(fin_rows, colWidths=[usable_w * 0.28, usable_w * 0.72])
            fin_tbl.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
                ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#EFF6FF')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(fin_tbl)

        # 5. Step/Executor Custom Field Inputs
        sfvs = detail.get('step_field_values') or []
        if sfvs:
            story.append(_p('III. Thông tin bổ sung tại bước phê duyệt / thực hiện', s_h2))
            sf_rows = [[_p('Trường / Bước', s_th), _p('Người nhập', s_th), _p('Giá trị ghi nhận', s_th)]]
            for item in sfvs:
                sf_rows.append([
                    _p(f"{item.get('field_label')} ({item.get('step_name')})", s_td),
                    _p(item.get('author_name'), s_td),
                    _p(item.get('value_display'), s_td),
                ])
            sf_tbl = Table(sf_rows, colWidths=[usable_w * 0.36, usable_w * 0.24, usable_w * 0.40], repeatRows=1)
            sf_tbl.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A8A')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(sf_tbl)

        # 6. Sequential Approval Route & Decisions
        steps = detail.get('steps') or []
        story.append(_p('IV. Tuyến phê duyệt & lịch sử quyết định', s_h2))
        if steps:
            max_ver = max((s.get('request_version') or 1) for s in steps)
            latest_steps = [s for s in steps if (s.get('request_version') or 1) == max_ver]
            st_rows = [[_p('Bước', s_th), _p('Người phê duyệt', s_th), _p('Trạng thái', s_th), _p('Thời điểm / Ý kiến', s_th)]]
            for st in latest_steps:
                elig_list = [
                    u.get('name', '') if isinstance(u, dict) else str(u)
                    for u in (st.get('eligible_users') or [])
                ]
                approvers_txt = ', '.join(x for x in elig_list if x) or st.get('approver_rule_label') or '—'
                decs = st.get('decisions') or []
                if decs:
                    dec_lines = []
                    for d_row in decs:
                        who = d_row.get('user_name') or ''
                        if d_row.get('acting_for'):
                            who = f"{who} (thay mặt {d_row['acting_for']})"
                        dec_lines.append(f"{who}: {d_row.get('decision_label') or d_row.get('decision')}" + (f" · {d_row['decided_at']}" if d_row.get('decided_at') else ''))
                    approvers_txt = '\n'.join(dec_lines)
                note_parts = []
                if st.get('decided_by') and st.get('decided_at'):
                    note_parts.append(f"{st['decided_by']} ({st['decided_at']})")
                if st.get('decision_note'):
                    note_parts.append(st['decision_note'])
                st_rows.append([
                    _p(st.get('name'), s_td),
                    _p(approvers_txt, s_td),
                    _p(st.get('state_label') or st.get('state'), s_td),
                    _p('\n'.join(note_parts) or '—', s_td),
                ])
            st_tbl = Table(st_rows, colWidths=[usable_w * 0.22, usable_w * 0.30, usable_w * 0.16, usable_w * 0.32], repeatRows=1)
            st_tbl.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17324D')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(st_tbl)
        else:
            story.append(_p('Chưa khởi tạo tuyến bước duyệt (hồ sơ nháp).', s_sub))

        if detail.get('execution_state') in ('done', 'cancelled'):
            story.append(Spacer(1, 5))
            exec_txt = detail.get('execution_result') if detail.get('execution_state') == 'done' else detail.get('execution_cancel_reason')
            story.append(_p(f"Thực hiện sau duyệt ({detail.get('execution_state_label')} · {detail.get('assigned_executor') or '—'} · {detail.get('execution_done_at') or ''}): {exec_txt or '—'}", s_val))

        if detail.get('approval_state') == 'invalidated':
            story.append(Spacer(1, 5))
            story.append(_p(f"VÔ HIỆU LỰC SAU DUYỆT bởi {detail.get('invalidated_by')} ({detail.get('invalidated_at')}): {detail.get('invalidated_reason')}", s_lbl))

        story.append(Spacer(1, 10))
        story.append(_p(
            f'Tài liệu tổng hợp phục vụ điều hành & lưu hành nội bộ tại {company_name}. '
            f'Quét mã QR hoặc mở đường dẫn {qr_target} để kiểm tra trạng thái hiệu lực mới nhất; '
            'không thay thế chữ ký số pháp lý bên ngoài.',
            s_foot,
        ))
        story.append(_p(f'Người xuất bản in: {self.env.user.name}', s_right))

        doc.build(story, onFirstPage=_decorate_page, onLaterPages=_decorate_page)
        return buf.getvalue(), f"{detail.get('code') or rec.id}.pdf"
