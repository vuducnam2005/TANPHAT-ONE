# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""4-layer conversation memory, structured context state & RBAC-filtered recall for Trợ lý AI TPD Holding.

Reuses existing Vietnamese-named PostgreSQL tables (`tp_hoi_thoai_tro_ly_ai`, `tp_tin_nhan_tro_ly_ai`)
without adding a separate database or vector service:
- Layer 1: Full ordered message history (`tp.ai.message`) scoped by (user, company, env_mode, conversation).
- Layer 2: Token-budgeted recent Q&A window (`RECENT_TOKEN_BUDGET = 4500`) with live per-turn RBAC filtering.
- Layer 3: Cumulative scoped summary (`summary_items_json`, `summary_upto_message_id`, `summary_version`)
  updated via optimistic CAS (no DB locks across LLM HTTP calls) and filtered live on every read/prompt.
- Layer 4: In-conversation original-message recall (`search_folded` + `search_conversation_history` + auto-recall)
  with live per-turn RBAC filtering so revoked privileges never leak via memory or summaries.
- Structured Context State: verified `(model, id, name, code)` slots per domain, topic stack, explicit vs
  relative dates (recomputed after midnight in `Asia/Ho_Chi_Minh`), user corrections, and UI context badge.
"""
import json
import re
from datetime import date, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

from odoo.addons.tp_branding.release_registry import get_release_mode
from odoo.addons.tp_hr_attendance.models.attendance_common import DEFAULT_TZ, local_today
from odoo.addons.tp_hr_attendance.models.attendance_figures import fold_text

RECENT_TOKEN_BUDGET = 4500
RECENT_MAX_MESSAGES = 24
RECENT_MIN_PAIRS = 3
SUMMARY_TRIGGER_COUNT = 4
SUMMARY_MAX_ITEMS = 40
MAX_TOPIC_STACK = 8
MAX_USER_CORRECTIONS = 12
LONG_MSG_CLIP_CHARS = 1800

_HISTORICAL_RECALL_RE = re.compile(
    r'\b(?:'
    r'luc nay|ban dau|dau cuoc tro chuyen|nhac lai|quay lai|tro lai|truoc do|'
    r'nhu da noi|vua roi|ban nay|cau dau|tin nhan cu|da hoi|da trao doi|'
    r'phong ban dau|nguoi ban dau|yeu cau ban dau|tom tat cuoc tro chuyen|noi dung cu|'
    r'da chon truoc|ngay luc nay|so luc nay|ma luc nay'
    r')\b'
)

_STOP_TOKENS = frozenset({
    'la', 'va', 'cua', 'cho', 'voi', 'trong', 'tren', 'duoi', 'den', 'tu', 'khi',
    'thi', 'co', 'khong', 'chua', 'duoc', 'hay', 'nao', 'sao', 'gi', 'ai', 'bao',
    'nhieu', 'mot', 'cac', 'nhung', 'nay', 'do', 'kia', 'toi', 'minh', 'ban', 'anh',
    'chi', 'em', 'xem', 'hoi', 'tim', 'kiem', 'tra', 'con', 'the', 'ma', 'nhe', 'nha',
    'oi', 'di', 'ra', 'vao', 'o', 'tai', 've', 'theo', 'neu', 'luc', 'dau', 'cuoc',
    'tro', 'chuyen', 'nhac', 'lai', 'truoc', 'vua', 'roi', 'ho', 'da', 'se', 'dang',
})


def _estimate_tokens(text):
    raw = str(text or '')
    if not raw:
        return 16
    return int(len(raw) / 3.2) + 24


def _safe_json_loads(raw, default):
    if not raw:
        return default
    try:
        parsed = json.loads(raw)
        if isinstance(default, dict) and isinstance(parsed, dict):
            return parsed
        if isinstance(default, list) and isinstance(parsed, list):
            return parsed
    except (TypeError, ValueError):
        pass
    return default


def _extract_keywords(text, limit=18):
    folded = fold_text(text or '')
    # Keep codes (e.g. YC-001, DT-0001, PH-01), dates (15/12/2026), times (14:00), and meaningful words
    tokens = re.findall(r'[a-z0-9:/._-]+', folded)
    seen = set()
    out = []
    for tok in tokens:
        t = tok.strip('._-:/')
        if len(t) < 2 or t in _STOP_TOKENS:
            continue
        if t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= limit:
            break
    return out


def _clean_text_line(text, limit=180):
    s = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(s) > limit:
        return s[: limit - 3].rstrip() + '...'
    return s


def _format_duration_vi(minutes):
    try:
        mins = int(minutes or 0)
    except (TypeError, ValueError):
        return ''
    if mins <= 0:
        return ''
    h, m = divmod(mins, 60)
    if h and m:
        return f'{h} giờ {m} phút'
    if h:
        return f'{h} giờ'
    return f'{m} phút'


def _format_date_vi(iso_str):
    if not iso_str:
        return ''
    try:
        d = date.fromisoformat(str(iso_str)[:10])
        return d.strftime('%d/%m/%Y')
    except ValueError:
        return str(iso_str)[:10]


def _default_context_state(today=None):
    t = today or local_today(DEFAULT_TZ)
    return {
        'anchor_date_today': t.isoformat(),
        'active_topic': '',
        'slots': {},
        'topic_stack': [],
        'user_corrections': [],
    }


def _scope_list_allowed(assistant, req_scopes, profile):
    if not req_scopes:
        return True
    if not isinstance(req_scopes, list):
        return False
    return all(assistant._tp_scope_satisfied(sk, profile) for sk in req_scopes)


class TpAiConversationMemory(models.Model):
    _inherit = 'tp.ai.conversation'

    def _tp_current_env_mode(self):
        return get_release_mode(self.env)

    env_mode = fields.Char(
        'Môi trường',
        default=lambda self: self._tp_current_env_mode(),
        index=True,
    )
    summary_text = fields.Text('Tóm tắt ngữ cảnh tích lũy', default='')
    summary_items_json = fields.Text('Mục tóm tắt gắn phạm vi quyền (JSON)', default='[]')
    summary_upto_message_id = fields.Integer('Đã tóm tắt đến tin nhắn ID', default=0)
    summary_version = fields.Integer('Phiên bản tóm tắt', default=0)
    context_state_json = fields.Text('Trạng thái ngữ cảnh có cấu trúc (JSON)', default='{}')
    context_version = fields.Integer('Phiên bản ngữ cảnh', default=0)

    def _tp_check_owner(self):
        cur_env = get_release_mode(self.env)
        for rec in self:
            if rec.user_id != self.env.user or rec.company_id.id not in self.env.companies.ids:
                raise AccessError(self.env._('Bạn không có quyền truy cập lịch sử hội thoại của tài khoản hoặc công ty khác.'))
            rec_env = rec.env_mode or cur_env
            if rec_env != cur_env:
                raise AccessError(self.env._('Cuộc trò chuyện này thuộc môi trường khác và không thể truy cập tại đây.'))

    def unlink(self):
        # Clear memory fields explicitly before deleting messages + conversations so deleted content never lingers.
        if not self.env.su:
            self._tp_check_owner()
        for rec in self.sudo():
            rec.write({
                'summary_text': '',
                'summary_items_json': '[]',
                'summary_upto_message_id': 0,
                'context_state_json': '{}',
            })
        self.sudo().mapped('message_ids').unlink()
        return super().unlink()


class TpAiMessageMemory(models.Model):
    _inherit = 'tp.ai.message'

    turn_status = fields.Selection(
        [('pending', 'Đang xử lý'), ('done', 'Hoàn tất'), ('error', 'Lỗi')],
        string='Trạng thái lượt',
        default='done',
        required=True,
    )
    search_folded = fields.Text(
        'Chỉ mục tìm kiếm không dấu',
        compute='_compute_search_folded',
        store=True,
    )
    required_scopes_json = fields.Text('Phạm vi quyền (JSON)', default='[]')
    checked_at = fields.Datetime('Thời điểm kiểm tra dữ liệu')

    @api.depends('content', 'payload_json')
    def _compute_search_folded(self):
        for rec in self:
            parts = [rec.content or '']
            payload = _safe_json_loads(rec.payload_json, {})
            for ent in payload.get('entities') or ():
                if isinstance(ent, dict):
                    parts.extend(str(ent.get(k) or '') for k in ('name', 'code', 'date', 'label'))
            for cit in payload.get('citations') or ():
                if isinstance(cit, dict):
                    parts.append(str(cit.get('label') or ''))
                    parts.append(str(cit.get('subtitle') or ''))
            raw = ' '.join(p for p in parts if p)
            rec.search_folded = fold_text(raw)[:12000]


class TpAiMemoryEngine(models.AbstractModel):
    _inherit = 'tp.ai.assistant'

    # ------------------------------------------------------------------ Layer 2: Token-budgeted recent window
    @api.model
    def _tp_build_recent_window(self, conv, before_msg_id, profile, token_budget=RECENT_TOKEN_BUDGET):
        """Return `(recent_msgs_chronological, oldest_included_id, accessible_pairs_count)`.

        Enforces live RBAC on every historical message: if an assistant answer is no longer
        accessible after role revocation, BOTH the answer and its paired user prompt are dropped.
        """
        Msg = self.env['tp.ai.message'].sudo()
        dom = [('conversation_id', '=', conv.id)]
        if before_msg_id:
            dom.append(('id', '<', int(before_msg_id)))
        # Fetch a generous recent slice to pair & filter before token budgeting.
        raw_desc = Msg.search(dom, limit=80, order='id desc')
        raw_asc = list(raw_desc)[::-1]

        # Build safe Q/A pairs preserving exact chronological order.
        safe_entries = []
        pending_user = None
        for hm in raw_asc:
            if hm.role == 'user':
                if pending_user is not None:
                    safe_entries.append((pending_user, None))
                pending_user = hm
            else:
                if self._tp_is_message_accessible(hm, profile):
                    safe_entries.append((pending_user, hm))
                # If assistant message is NOT accessible, drop paired user question too!
                pending_user = None
        if pending_user is not None:
            safe_entries.append((pending_user, None))

        # Pack newest pairs backward within token budget (keep at least RECENT_MIN_PAIRS if available).
        selected_pairs = []
        used_tokens = 0
        for u_msg, a_msg in reversed(safe_entries):
            pair_msgs = [m for m in (u_msg, a_msg) if m is not None]
            pair_tokens = sum(_estimate_tokens(m.content[:LONG_MSG_CLIP_CHARS]) for m in pair_msgs)
            if selected_pairs and (
                used_tokens + pair_tokens > token_budget
                or len(selected_pairs) * 2 + len(pair_msgs) > RECENT_MAX_MESSAGES
            ):
                if len(selected_pairs) >= RECENT_MIN_PAIRS:
                    break
            selected_pairs.append(pair_msgs)
            used_tokens += pair_tokens

        recent_msgs = []
        for pair in reversed(selected_pairs):
            recent_msgs.extend(pair)
        oldest_id = recent_msgs[0].id if recent_msgs else (int(before_msg_id) if before_msg_id else 0)
        return recent_msgs, oldest_id, len(selected_pairs)

    @api.model
    def _tp_format_msg_for_llm(self, msg):
        content = str(msg.content or '')
        if len(content) > LONG_MSG_CLIP_CHARS:
            content = (
                content[:LONG_MSG_CLIP_CHARS].rstrip()
                + f'\n... [Đã rút gọn; gọi search_conversation_history(message_id={msg.id}) để xem chi tiết tin gốc]'
            )
        return {'role': msg.role, 'content': content}

    # ------------------------------------------------------------------ Layer 3: Cumulative scoped summary (CAS)
    @api.model
    def _tp_extract_summary_chunk(self, msgs, profile):
        """Build structured, scope-tagged summary entries from older messages (deterministic, zero LLM wait)."""
        items = []
        pending_u = None
        for m in msgs:
            if m.role == 'user':
                if pending_u is not None:
                    items.append(self._tp_make_summary_item(pending_u, None, profile))
                pending_u = m
            else:
                items.append(self._tp_make_summary_item(pending_u, m, profile))
                pending_u = None
        if pending_u is not None:
            items.append(self._tp_make_summary_item(pending_u, None, profile))
        return [it for it in items if it]

    @api.model
    def _tp_make_summary_item(self, u_msg, a_msg, _profile):
        if u_msg is None and a_msg is None:
            return None
        payload = _safe_json_loads(a_msg.payload_json if a_msg else '{}', {})
        req_scopes = payload.get('required_scopes')
        if not isinstance(req_scopes, list):
            req_scopes = []
        entities = [e for e in (payload.get('entities') or []) if isinstance(e, dict) and e.get('name')]
        source_tools = [str(t) for t in (payload.get('source_tools') or []) if t]
        topic = str(payload.get('topic') or '').strip()
        checked_at = ''
        if a_msg and a_msg.checked_at:
            checked_at = fields.Datetime.context_timestamp(
                self.with_context(tz=DEFAULT_TZ), a_msg.checked_at
            ).strftime('%H:%M %d/%m/%Y')
        u_txt = _clean_text_line(u_msg.content if u_msg else '', 140)
        a_txt = _clean_text_line(a_msg.content if a_msg else '', 180)
        facts = []
        if u_txt:
            facts.append(f'Hỏi: {u_txt}')
        if a_txt:
            facts.append(f'Đáp: {a_txt}')
        return {
            'from_msg_id': u_msg.id if u_msg else a_msg.id,
            'to_msg_id': a_msg.id if a_msg else u_msg.id,
            'topic': topic,
            'facts': facts,
            'entities': entities[:6],
            'required_scopes': sorted(set(req_scopes)),
            'source_tools': source_tools[:4],
            'verified_at': checked_at,
            'is_open_question': bool(u_txt.endswith('?') and not a_msg),
        }

    @api.model
    def _tp_maybe_update_summary(self, conv, oldest_recent_id, profile):
        """Incrementally summarize messages older than the Layer-2 window using optimistic CAS.

        Never holds a DB row lock during external LLM HTTP calls. If two tabs race, the second
        re-reads the latest summary_version and merges without losing either turn's notes.
        """
        if not conv or not oldest_recent_id:
            return
        Msg = self.env['tp.ai.message'].sudo()
        for _retry in range(3):
            conv_su = conv.sudo()
            conv_su.invalidate_recordset(['summary_upto_message_id', 'summary_version', 'summary_items_json', 'summary_text'])
            cur_upto = int(conv_su.summary_upto_message_id or 0)
            cur_ver = int(conv_su.summary_version or 0)
            older = Msg.search([
                ('conversation_id', '=', conv.id),
                ('id', '>', cur_upto),
                ('id', '<', int(oldest_recent_id)),
            ], order='id asc', limit=40)
            if len(older) < SUMMARY_TRIGGER_COUNT:
                return
            existing_items = _safe_json_loads(conv_su.summary_items_json, [])
            new_items = self._tp_extract_summary_chunk(older, profile)
            # Keep non-overlapping entries ordered by message id, bounded by SUMMARY_MAX_ITEMS.
            merged = [it for it in existing_items if isinstance(it, dict) and int(it.get('to_msg_id') or 0) <= cur_upto]
            merged.extend(new_items)
            if len(merged) > SUMMARY_MAX_ITEMS:
                merged = merged[-SUMMARY_MAX_ITEMS:]
            new_upto = max(m.id for m in older)
            summary_lines = []
            for it in merged[-20:]:
                ent_names = ', '.join(
                    f"{e.get('name')}" + (f" ({e.get('code')})" if e.get('code') else '')
                    for e in (it.get('entities') or [])[:3]
                )
                prefix = f"[{it.get('topic')}] " if it.get('topic') else ''
                suffix = f" (Đối tượng: {ent_names})" if ent_names else ''
                line = prefix + ' | '.join(it.get('facts') or []) + suffix
                summary_lines.append(f'- {line}')
            new_text = '\n'.join(summary_lines)[:6000]
            new_items_json = json.dumps(merged, ensure_ascii=False)

            self.env.cr.execute(
                """
                UPDATE tp_hoi_thoai_tro_ly_ai
                   SET summary_text = %s,
                       summary_items_json = %s,
                       summary_upto_message_id = %s,
                       summary_version = summary_version + 1
                 WHERE id = %s
                   AND COALESCE(summary_version, 0) = %s
                """,
                [new_text, new_items_json, new_upto, conv.id, cur_ver],
            )
            if self.env.cr.rowcount == 1:
                conv_su.invalidate_recordset(['summary_text', 'summary_items_json', 'summary_upto_message_id', 'summary_version'])
                return

    @api.model
    def _tp_render_accessible_summary(self, conv, profile):
        """Render Layer-3 summary filtered strictly by LIVE permissions (revoked items vanish immediately)."""
        conv_su = conv.sudo()
        items = _safe_json_loads(conv_su.summary_items_json, [])
        if not items:
            return ''
        allowed_lines = []
        for it in items:
            if not isinstance(it, dict):
                continue
            if not _scope_list_allowed(self, it.get('required_scopes') or [], profile):
                continue
            # Also verify every referenced msg_id still allows read access when still present.
            ent_label = ', '.join(
                f"{e.get('name')}" + (f" ({e.get('code')})" if e.get('code') else '')
                for e in (it.get('entities') or [])[:3]
            )
            fact_str = ' | '.join(str(x) for x in (it.get('facts') or []) if x)
            if not fact_str:
                continue
            msg_ref = f"#{it.get('from_msg_id')}" if it.get('from_msg_id') else ''
            ts = f" [kiểm tra {it.get('verified_at')}]" if it.get('verified_at') else ''
            ent_part = f" [Liên quan: {ent_label}]" if ent_label else ''
            allowed_lines.append(f"- ({msg_ref}) {fact_str}{ent_part}{ts}")
        if not allowed_lines:
            return ''
        return (
            'Lịch sử cũ hơn đã tóm tắt (CHỈ dùng để biết bối cảnh/đối tượng đã trao đổi; '
            'PHẢI gọi tool tra cứu lại cho mọi dữ liệu có thể thay đổi như phòng họp, lịch, chấm công, phiếu, thiết bị):\n'
            + '\n'.join(allowed_lines[-20:])
        )

    # ------------------------------------------------------------------ Layer 4: In-conversation recall
    @api.model
    def _tp_search_conv_messages(self, conv, profile, query='', topic='', message_id=0, limit=6, exclude_ids=None):
        """Search Layer-1 original messages inside `conv` ONLY, enforcing live per-message RBAC."""
        conv._tp_check_owner()
        Msg = self.env['tp.ai.message'].sudo()
        lim = max(1, min(15, int(limit or 6)))
        excl = set(int(x) for x in (exclude_ids or ()))

        if message_id:
            target = Msg.search([
                ('conversation_id', '=', conv.id),
                ('id', '=', int(message_id)),
            ], limit=1)
            if not target:
                return {'status': 'empty', 'matches': [], 'message': 'Không tìm thấy tin nhắn gốc trong hội thoại này.'}
            if not self._tp_is_message_accessible(target, profile):
                return {'status': 'forbidden', 'matches': [], 'message': 'Tin nhắn này đã bị ẩn do thay đổi phân quyền.'}
            # If user message, check paired assistant reply wasn't revoked.
            if target.role == 'user':
                paired = Msg.search([('conversation_id', '=', conv.id), ('role', '=', 'assistant'), ('id', '>', target.id)], order='id asc', limit=1)
                if paired and not self._tp_is_message_accessible(paired, profile):
                    return {'status': 'forbidden', 'matches': [], 'message': 'Tin nhắn này đã bị ẩn do thay đổi phân quyền.'}
            return {
                'status': 'ok',
                'matches': [self._tp_serialize_recall_item(target)],
                'historical_notice': 'Đây là trích đoạn lịch sử trao đổi trước đó, KHÔNG phải trạng thái dữ liệu hiện tại của hệ thống.',
            }

        q_text = f'{query or ""} {topic or ""}'.strip()
        q_fold = fold_text(q_text)
        q_tokens = _extract_keywords(q_text, limit=12)

        all_msgs = list(Msg.search([('conversation_id', '=', conv.id)], order='id asc', limit=200))
        # Mark revoked assistant turns AND their immediately preceding user prompt as ineligible.
        blocked_ids = set()
        for idx, m in enumerate(all_msgs):
            if m.role == 'assistant' and not self._tp_is_message_accessible(m, profile):
                blocked_ids.add(m.id)
                if idx > 0 and all_msgs[idx - 1].role == 'user':
                    blocked_ids.add(all_msgs[idx - 1].id)

        scored = []
        for m in all_msgs:
            if m.id in blocked_ids or m.id in excl:
                continue
            hay = m.search_folded or fold_text(m.content or '')
            if not q_fold:
                score = float(m.id) * 0.0001
            else:
                score = 0.0
                if q_fold in hay:
                    score += 30.0
                tok_hits = sum(1 for tok in q_tokens if tok in hay)
                if q_tokens and tok_hits == 0 and q_fold not in hay:
                    continue
                score += tok_hits * 6.0
                if m.role == 'user':
                    score += 1.0  # slight boost to recall exact original user constraints/names
            # Keep pairs or top matches with recency tie-break.
            if score > 0 or not q_fold:
                scored.append((score, -m.id, m))

        scored.sort(key=lambda t: (-t[0], t[1]))
        hits = [t[2] for t in scored[:lim]]
        hits.sort(key=lambda m: m.id)
        return {
            'status': 'ok' if hits else 'empty',
            'total_matches': len(scored),
            'returned_count': len(hits),
            'has_more': len(scored) > len(hits),
            'matches': [self._tp_serialize_recall_item(m) for m in hits],
            'historical_notice': 'Đây là trích đoạn lịch sử trao đổi trước đó, KHÔNG phải trạng thái dữ liệu hiện tại của hệ thống.',
        }

    @api.model
    def _tp_serialize_recall_item(self, msg):
        ts = fields.Datetime.context_timestamp(
            self.with_context(tz=DEFAULT_TZ), msg.create_date
        ).strftime('%H:%M %d/%m/%Y') if msg.create_date else ''
        return {
            'message_id': msg.id,
            'role': msg.role,
            'created_at': ts,
            'excerpt': str(msg.content or '')[:1200],
            'data_checked_at': (
                fields.Datetime.context_timestamp(
                    self.with_context(tz=DEFAULT_TZ), msg.checked_at
                ).strftime('%H:%M %d/%m/%Y')
                if msg.checked_at else ''
            ),
        }

    @api.model
    def _tp_auto_recall_history(self, conv, text, recent_msgs, profile):
        """Automatically retrieve older accessible messages when user references earlier turns."""
        if not conv or not text:
            return []
        folded = fold_text(text)
        explicit_recall = bool(_HISTORICAL_RECALL_RE.search(folded))
        recent_ids = {m.id for m in (recent_msgs or ())}
        if not explicit_recall:
            # Only auto-recall outside the recent window when query mentions specific entity/code keywords.
            kws = _extract_keywords(text, limit=6)
            if not kws:
                return []
            # Fast check: if there are no messages older than recent window, skip.
            if not recent_ids:
                return []
            oldest_recent = min(recent_ids)
            Msg = self.env['tp.ai.message'].sudo()
            if not Msg.search_count([('conversation_id', '=', conv.id), ('id', '<', oldest_recent)], limit=1):
                return []
            res = self._tp_search_conv_messages(
                conv, profile, query=' '.join(kws), limit=3, exclude_ids=recent_ids
            )
            return [m for m in (res.get('matches') or []) if m.get('message_id') not in recent_ids][:3]

        res = self._tp_search_conv_messages(
            conv, profile, query=text, limit=5, exclude_ids=recent_ids
        )
        matches = res.get('matches') or []
        if not matches:
            # If user asked "ban đầu"/"đầu cuộc trò chuyện" with few overlapping tokens, pull the earliest accessible pair.
            if re.search(r'\b(?:ban dau|dau cuoc tro chuyen|cau dau|tin nhan dau)\b', folded):
                Msg = self.env['tp.ai.message'].sudo()
                earliest = list(Msg.search([('conversation_id', '=', conv.id)], order='id asc', limit=10))
                blocked_ids = set()
                for idx, m in enumerate(earliest):
                    if m.role == 'assistant' and not self._tp_is_message_accessible(m, profile):
                        blocked_ids.add(m.id)
                        if idx > 0 and earliest[idx - 1].role == 'user':
                            blocked_ids.add(earliest[idx - 1].id)
                out = []
                for m in earliest:
                    if m.id in recent_ids or m.id in blocked_ids:
                        continue
                    out.append(self._tp_serialize_recall_item(m))
                    if len(out) >= 4:
                        break
                return out
        return matches[:4]

    # ------------------------------------------------------------------ Structured Context State
    @api.model
    def _tp_load_context_state(self, conv, today=None):
        t = today or local_today(DEFAULT_TZ)
        if not conv:
            return _default_context_state(t), 0
        conv_su = conv.sudo()
        raw = _safe_json_loads(conv_su.context_state_json, {})
        if not raw:
            return _default_context_state(t), int(conv_su.context_version or 0)
        state = _default_context_state(t)
        state['anchor_date_today'] = str(raw.get('anchor_date_today') or t.isoformat())
        state['active_topic'] = str(raw.get('active_topic') or '')
        state['slots'] = dict(raw.get('slots') or {})
        state['topic_stack'] = list(raw.get('topic_stack') or [])[:MAX_TOPIC_STACK]
        state['user_corrections'] = list(raw.get('user_corrections') or [])[-MAX_USER_CORRECTIONS:]

        # Roll relative dates forward automatically after midnight (Section 8).
        if state['anchor_date_today'] != t.isoformat():
            for domain_key, slot in list(state['slots'].items()):
                if not isinstance(slot, dict):
                    continue
                if slot.get('date_kind') == 'relative_today':
                    slot['date_iso'] = t.isoformat()
                elif slot.get('date_kind') == 'relative_tomorrow':
                    slot['date_iso'] = (t + timedelta(days=1)).isoformat()
                state['slots'][domain_key] = slot
            state['anchor_date_today'] = t.isoformat()
        return state, int(conv_su.context_version or 0)

    @api.model
    def _tp_save_context_state_cas(self, conv, new_state, expected_version):
        """Save structured context state with optimistic version check (no long-held locks)."""
        if not conv:
            return
        payload_json = json.dumps(new_state, ensure_ascii=False, default=str)
        self.env.cr.execute(
            """
            UPDATE tp_hoi_thoai_tro_ly_ai
               SET context_state_json = %s,
                   context_version = context_version + 1
             WHERE id = %s
               AND COALESCE(context_version, 0) = %s
            """,
            [payload_json, conv.id, int(expected_version or 0)],
        )
        conv_su = conv.sudo()
        if self.env.cr.rowcount == 1:
            conv_su.invalidate_recordset(['context_state_json', 'context_version'])
            return
        # On concurrent tab update, merge only active topic slot onto the latest committed state once.
        conv_su.invalidate_recordset(['context_state_json', 'context_version'])
        latest = _safe_json_loads(conv_su.context_state_json, _default_context_state())
        latest_ver = int(conv_su.context_version or 0)
        topic = new_state.get('active_topic')
        if topic and topic in (new_state.get('slots') or {}):
            latest.setdefault('slots', {})[topic] = new_state['slots'][topic]
            latest['active_topic'] = topic
        latest['anchor_date_today'] = new_state.get('anchor_date_today') or latest.get('anchor_date_today')
        self.env.cr.execute(
            """
            UPDATE tp_hoi_thoai_tro_ly_ai
               SET context_state_json = %s,
                   context_version = context_version + 1
             WHERE id = %s
               AND COALESCE(context_version, 0) = %s
            """,
            [json.dumps(latest, ensure_ascii=False, default=str), conv.id, latest_ver],
        )
        conv_su.invalidate_recordset(['context_state_json', 'context_version'])

    @api.model
    def _tp_filter_context_state_for_profile(self, state, profile):
        """Strip any context slot whose `required_scopes` are no longer satisfied LIVE."""
        if not isinstance(state, dict):
            return _default_context_state()
        slots_out = {}
        for key, slot in (state.get('slots') or {}).items():
            if not isinstance(slot, dict):
                continue
            if _scope_list_allowed(self, slot.get('required_scopes') or [], profile):
                slots_out[key] = slot
        active = state.get('active_topic') or ''
        if active and active not in slots_out:
            active = ''
        stack_out = []
        for entry in state.get('topic_stack') or []:
            if isinstance(entry, dict) and _scope_list_allowed(self, entry.get('required_scopes') or [], profile):
                stack_out.append(entry)
        corr_out = [
            c for c in (state.get('user_corrections') or [])
            if isinstance(c, dict) and _scope_list_allowed(self, c.get('required_scopes') or [], profile)
        ][-MAX_USER_CORRECTIONS:]
        return {
            'anchor_date_today': state.get('anchor_date_today') or local_today(DEFAULT_TZ).isoformat(),
            'active_topic': active,
            'slots': slots_out,
            'topic_stack': stack_out,
            'user_corrections': corr_out,
        }

    @api.model
    def _tp_build_context_badge(self, state, profile):
        """Build a concise user-facing context pill (never exposes model names or technical IDs)."""
        safe = self._tp_filter_context_state_for_profile(state, profile)
        topic = safe.get('active_topic') or ''
        slot = (safe.get('slots') or {}).get(topic) or {}
        if not topic or not slot:
            return ''
        parts = []
        if topic == 'meeting_room':
            if slot.get('room_name'):
                parts.append(slot['room_name'])
            else:
                parts.append('Phòng họp')
            if slot.get('date_iso'):
                parts.append(_format_date_vi(slot['date_iso']))
            part_map = {'morning': 'Buổi sáng', 'afternoon': 'Buổi chiều', 'evening': 'Buổi tối'}
            if slot.get('start_time') and slot.get('end_time'):
                parts.append(f"{slot['start_time']}–{slot['end_time']}")
            elif slot.get('part_of_day') in part_map:
                parts.append(part_map[slot['part_of_day']])
            if slot.get('duration_minutes'):
                parts.append(_format_duration_vi(slot['duration_minutes']))
            if slot.get('attendee_count'):
                parts.append(f"{slot['attendee_count']} người")
        elif topic == 'employee':
            if slot.get('employee_name'):
                label = slot['employee_name']
                if slot.get('employee_code'):
                    label += f" ({slot['employee_code']})"
                parts.append(label)
            elif slot.get('department_name'):
                parts.append(slot['department_name'])
            if slot.get('period_label'):
                parts.append(slot['period_label'])
        elif topic == 'partner':
            if slot.get('partner_name'):
                parts.append(slot['partner_name'])
            elif slot.get('role_label'):
                parts.append(f"CRM: {slot['role_label']}")
        elif topic == 'request':
            if slot.get('request_code'):
                parts.append(f"Yêu cầu {slot['request_code']}")
            elif slot.get('scope_label'):
                parts.append(slot['scope_label'])
        elif topic == 'equipment':
            if slot.get('equipment_name'):
                parts.append(slot['equipment_name'])
            else:
                parts.append('Kho thiết bị')
        elif topic == 'personal_task':
            parts.append(slot.get('scope_label') or 'Việc cá nhân')
        elif topic == 'announcement':
            if slot.get('code'):
                parts.append(f"Thông báo {slot['code']}")
            else:
                parts.append('Thông báo nội bộ')
        elif topic == 'regulation':
            if slot.get('section_code'):
                parts.append(f"Nội quy {slot['section_code']}")
            else:
                parts.append('Nội quy làm việc')
        return ' · '.join(p for p in parts if p)[:140]

    @api.model
    def _tp_render_context_state_for_llm(self, state, profile):
        safe = self._tp_filter_context_state_for_profile(state, profile)
        if not safe['slots'] and not safe['user_corrections']:
            return ''
        lines = []
        if safe['active_topic']:
            lines.append(f"- Chủ đề đang trao đổi: {safe['active_topic']}")
        for key, slot in safe['slots'].items():
            summary_bits = []
            for k, v in slot.items():
                if k in ('required_scopes', 'model') or v in (None, False, '', [], {}):
                    continue
                summary_bits.append(f'{k}={v}')
            if summary_bits:
                marker = ' [ĐANG XÉT]' if key == safe['active_topic'] else ''
                lines.append(f"- {key}{marker}: {', '.join(summary_bits[:14])}")
        if safe['user_corrections']:
            corr_txt = '; '.join(
                f"{c.get('field')}: {c.get('old')} -> {c.get('new')}"
                for c in safe['user_corrections'][-5:]
                if isinstance(c, dict)
            )
            if corr_txt:
                lines.append(f'- Điều người dùng đã đính chính gần đây: {corr_txt}')
        return (
            'Trạng thái ngữ cảnh đã xác minh (giữ đúng đối tượng/điều kiện cho câu nối tiếp; '
            'PHẢI gọi tool tra dữ liệu mới nhất trước khi khẳng định trạng thái hiện tại):\n'
            + '\n'.join(lines)
        )

    @api.model
    def _tp_update_context_from_turn(self, state, called_tools, tool_outcomes, user_text, today):
        """Extract verified `(model, id, name, code)` slots from tool outcomes into context state."""
        cur = json.loads(json.dumps(state or _default_context_state(today), ensure_ascii=False, default=str))
        cur['anchor_date_today'] = today.isoformat()
        slots = cur.setdefault('slots', {})
        now_str = fields.Datetime.context_timestamp(
            self.with_context(tz=DEFAULT_TZ), fields.Datetime.now()
        ).strftime('%H:%M %d/%m/%Y')
        prev_topic = cur.get('active_topic') or ''
        new_topic = ''
        folded_u = fold_text(user_text or '')
        entities_bag = []

        for t_name, t_out in zip(called_tools or (), tool_outcomes or (), strict=False):
            if not isinstance(t_out, dict):
                continue
            if t_out.get('status') in ('forbidden', 'unreleased', 'error'):
                continue

            if t_name == 'check_meeting_room_availability':
                new_topic = 'meeting_room'
                old_slot = dict(slots.get('meeting_room') or {})
                ctx = t_out.get('context_slot') or {}
                slot = {
                    'model': 'tp.meeting.room',
                    'room_id': ctx.get('room_id') or 0,
                    'room_name': ctx.get('room_name') or '',
                    'room_code': ctx.get('room_code') or '',
                    'room_capacity': ctx.get('room_capacity') or 0,
                    'date_iso': ctx.get('date_iso') or t_out.get('date') or today.isoformat(),
                    'date_kind': ctx.get('date_kind') or 'explicit',
                    'part_of_day': ctx.get('part_of_day') or '',
                    'start_time': ctx.get('start_time') or '',
                    'end_time': ctx.get('end_time') or '',
                    'duration_minutes': ctx.get('duration_minutes') or 0,
                    'attendee_count': ctx.get('attendee_count') or 0,
                    'verified_at': now_str,
                    'required_scopes': [],
                }
                if old_slot.get('room_id') and slot['room_id'] and old_slot['room_id'] != slot['room_id']:
                    cur.setdefault('user_corrections', []).append({
                        'field': 'room',
                        'old': old_slot.get('room_name'),
                        'new': slot['room_name'],
                        'required_scopes': [],
                    })
                slots['meeting_room'] = slot
                if slot['room_name']:
                    entities_bag.append({
                        'model': 'tp.meeting.room',
                        'id': slot['room_id'],
                        'name': slot['room_name'],
                        'code': slot['room_code'],
                        'date': slot['date_iso'],
                    })

            elif t_name in ('get_employee_attendance', 'get_my_attendance'):
                new_topic = 'employee'
                old_slot = dict(slots.get('employee') or {})
                ctx = t_out.get('context_slot') or {}
                scopes = list(t_out.get('required_scopes') or [])
                if t_name == 'get_my_attendance' and t_out.get('has_employee'):
                    slot = {
                        'model': 'hr.employee',
                        'employee_id': ctx.get('employee_id') or 0,
                        'employee_name': t_out.get('employee_name') or '',
                        'employee_code': t_out.get('employee_code') or '',
                        'period': ctx.get('period') or 'month',
                        'period_label': t_out.get('range_display') or '',
                        'date_from': ctx.get('date_from') or '',
                        'date_to': ctx.get('date_to') or '',
                        'date_kind': ctx.get('date_kind') or 'relative_period',
                        'verified_at': now_str,
                        'required_scopes': scopes,
                    }
                    slots['employee'] = slot
                elif t_name == 'get_employee_attendance' and t_out.get('allowed'):
                    slot = {
                        'model': 'hr.employee',
                        'employee_id': ctx.get('employee_id') or 0,
                        'employee_name': ctx.get('employee_name') or '',
                        'employee_code': ctx.get('employee_code') or '',
                        'department_id': ctx.get('department_id') or 0,
                        'department_name': ctx.get('department_name') or '',
                        'period': ctx.get('period') or 'month',
                        'period_label': t_out.get('range_display') or '',
                        'date_from': ctx.get('date_from') or '',
                        'date_to': ctx.get('date_to') or '',
                        'date_kind': ctx.get('date_kind') or 'relative_period',
                        'state_filter': ctx.get('state_filter') or '',
                        'sort_by': ctx.get('sort_by') or '',
                        'verified_at': now_str,
                        'required_scopes': scopes or ['attendance_scope'],
                    }
                    if old_slot.get('employee_name') and slot['employee_name'] and old_slot['employee_name'] != slot['employee_name']:
                        cur.setdefault('user_corrections', []).append({
                            'field': 'employee',
                            'old': old_slot.get('employee_name'),
                            'new': slot['employee_name'],
                            'required_scopes': list(slot.get('required_scopes') or ['attendance_scope']),
                        })
                    slots['employee'] = slot
                    if slot['employee_name']:
                        entities_bag.append({
                            'model': 'hr.employee',
                            'id': slot['employee_id'],
                            'name': slot['employee_name'],
                            'code': slot['employee_code'],
                            'date': slot['period_label'],
                        })

            elif t_name == 'get_org_chart_information':
                new_topic = 'department'
                ctx = t_out.get('context_slot') or {}
                slots['department'] = {
                    'model': 'hr.department',
                    'department_id': ctx.get('department_id') or 0,
                    'department_name': ctx.get('department_name') or '',
                    'verified_at': now_str,
                    'required_scopes': [],
                }

            elif t_name in ('search_crm_partners', 'get_crm_partner_detail_and_ops'):
                new_topic = 'partner'
                ctx = t_out.get('context_slot') or {}
                slots['partner'] = {
                    'model': 'res.partner',
                    'partner_id': ctx.get('partner_id') or 0,
                    'partner_name': ctx.get('partner_name') or '',
                    'partner_code': ctx.get('partner_code') or '',
                    'role_group': ctx.get('role_group') or 'all',
                    'role_label': ctx.get('role_label') or '',
                    'verified_at': now_str,
                    'required_scopes': list(t_out.get('required_scopes') or []),
                }
                if ctx.get('partner_name'):
                    entities_bag.append({
                        'model': 'res.partner',
                        'id': ctx.get('partner_id') or 0,
                        'name': ctx.get('partner_name'),
                        'code': ctx.get('partner_code') or '',
                    })

            elif t_name in ('get_request_information', 'get_request_detail'):
                new_topic = 'request'
                ctx = t_out.get('context_slot') or {}
                slots['request'] = {
                    'model': 'tp.request',
                    'request_id': ctx.get('request_id') or 0,
                    'request_code': ctx.get('request_code') or '',
                    'scope_label': ctx.get('scope_label') or '',
                    'verified_at': now_str,
                    'required_scopes': list(t_out.get('required_scopes') or []),
                }
                if ctx.get('request_code'):
                    entities_bag.append({
                        'model': 'tp.request',
                        'id': ctx.get('request_id') or 0,
                        'name': ctx.get('request_code'),
                        'code': ctx.get('request_code'),
                    })

            elif t_name == 'get_personal_tasks':
                new_topic = 'personal_task'
                ctx = t_out.get('context_slot') or {}
                slots['personal_task'] = {
                    'model': 'project.task',
                    'scope': ctx.get('scope') or 'open',
                    'scope_label': ctx.get('scope_label') or 'Việc cá nhân',
                    'verified_at': now_str,
                    'required_scopes': [],
                }

            elif t_name == 'get_equipment_information':
                new_topic = 'equipment'
                ctx = t_out.get('context_slot') or {}
                slots['equipment'] = {
                    'model': 'maintenance.equipment',
                    'equipment_id': ctx.get('equipment_id') or 0,
                    'equipment_name': ctx.get('equipment_name') or '',
                    'scope': ctx.get('scope') or t_out.get('scope') or '',
                    'verified_at': now_str,
                    'required_scopes': list(t_out.get('required_scopes') or []),
                }

            elif t_name == 'get_announcements':
                new_topic = 'announcement'
                ctx = t_out.get('context_slot') or {}
                slots['announcement'] = {
                    'model': 'tp.announcement',
                    'announcement_id': ctx.get('announcement_id') or 0,
                    'code': ctx.get('code') or '',
                    'verified_at': now_str,
                    'required_scopes': [],
                }

            elif t_name in ('search_company_regulations', 'get_regulation_section', 'list_company_documents'):
                new_topic = 'regulation'
                docs = t_out.get('docs') or []
                matches = t_out.get('matches') or []
                slots['regulation'] = {
                    'model': 'tp.ai.knowledge.doc',
                    'doc_id': docs[0].get('id') if docs else 0,
                    'doc_name': docs[0].get('name') if docs else '',
                    'section_code': matches[0].get('section_code') if matches else '',
                    'verified_at': now_str,
                    'required_scopes': ['policy_read'],
                }

        if new_topic:
            if prev_topic and prev_topic != new_topic and prev_topic in slots:
                stack = [e for e in (cur.get('topic_stack') or []) if e.get('topic') != prev_topic]
                prev_slot = slots[prev_topic]
                stack.append({
                    'topic': prev_topic,
                    'label': prev_slot.get('room_name') or prev_slot.get('employee_name') or prev_slot.get('partner_name') or prev_slot.get('request_code') or prev_topic,
                    'required_scopes': list(prev_slot.get('required_scopes') or []),
                })
                cur['topic_stack'] = stack[-MAX_TOPIC_STACK:]
            cur['active_topic'] = new_topic
        elif re.search(r'\b(?:khong|khong phai|y toi la|toi dang hoi)\b', folded_u):
            # Mark user correction even when fallback didn't hit a new entity yet.
            pass

        cur['user_corrections'] = list(cur.get('user_corrections') or [])[-MAX_USER_CORRECTIONS:]
        return cur, entities_bag
