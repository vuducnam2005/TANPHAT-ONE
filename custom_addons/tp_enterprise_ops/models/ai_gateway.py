# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Backend OpenAI-compatible AI gateway client, retry/fallback policy, and response sanitizer."""
import copy
import os
import re
import time
import uuid

import requests

from odoo import _, api, fields, models
from odoo.tools import config

from .ai_config import _validate_base_url
from odoo.addons.tp_hr_attendance.models.attendance_common import DEFAULT_TZ

_SAFE_LEAK_PATTERNS = (
    (re.compile(r'https?://[^\s\)\]]*generativelanguage\.googleapis\.com[^\s\)\]]*', re.I), '[địa chỉ dịch vụ nội bộ]'),
    (re.compile(r'https?://[^\s\)\]]*aiplatform\.googleapis\.com[^\s\)\]]*', re.I), '[địa chỉ dịch vụ nội bộ]'),
    (re.compile(r'https?://(?:127\.0\.0\.1|localhost|host\.docker\.internal|tp-9router|9router)(?::\d+)?[^\s\)\]]*', re.I), '[địa chỉ nội bộ]'),
    (re.compile(r'\b(?:tp-)?9\s*router\b', re.I), 'hệ thống điều phối'),
    (re.compile(r'\bomniroute\b', re.I), 'hệ thống điều phối'),
    (re.compile(r'\bgenerativelanguage\.googleapis\.com\b', re.I), 'dịch vụ AI'),
    (re.compile(r'\baiplatform\.googleapis\.com\b', re.I), 'dịch vụ AI'),
    (re.compile(r'\bhost\.docker\.internal\b', re.I), '[máy chủ nội bộ]'),
    (re.compile(r'\b(?:gemini|cx|ag|kc|kgw|oc|mmf)/[a-z0-9._:/-]+\b', re.I), 'mô hình AI'),
    (re.compile(r'\b(?:gemini|claude|gpt|nemotron|deepseek)-[a-z0-9._-]+\b', re.I), 'mô hình AI'),
    (re.compile(r'\b(?:google\s+ai\s+studio|ai\s+studio|openai)\b', re.I), 'nền tảng AI'),
    (re.compile(r'\b(?:AQ|sk|AIza)[A-Za-z0-9._-]{12,}\b'), '[REDACTED]'),
    (re.compile(r'Bearer\s+[A-Za-z0-9._-]{8,}', re.I), 'Bearer [REDACTED]'),
    (re.compile(r'\b(?:external_llm_enabled|policy_notice|TP_AI_[A-Z0-9_]+)\b'), 'cấu hình hệ thống'),
    (re.compile(r'\bHTTP\s*(?:401|403|404|429|500|502|503|504)\b', re.I), 'lỗi kết nối'),
)


class AiGatewayError(Exception):
    """Typed gateway error normalized for safe caller handling."""

    def __init__(self, code, message, *, http_status=0, requested_model='', attempt_count=1, fallback_used=False):
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.requested_model = requested_model
        self.attempt_count = attempt_count
        self.fallback_used = fallback_used


def sanitize_public_text(text, extra_secrets=None):
    """Strip any provider, model ID, gateway name, URL, header, or key leaks before UI display."""
    cleaned = str(text or '').strip()
    if not cleaned:
        return ''
    for sec in extra_secrets or ():
        sec_str = str(sec or '').strip()
        if len(sec_str) >= 6 and sec_str in cleaned:
            cleaned = cleaned.replace(sec_str, '[REDACTED]')
    for pattern, repl in _SAFE_LEAK_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    # Collapse suspicious repeated spaces from redactions while keeping newlines/tables intact
    lines = [re.sub(r'[ \t]{2,}', ' ', ln).rstrip() for ln in cleaned.splitlines()]
    return '\n'.join(lines).strip()


def _is_endpoint_not_found(status_code, err_text, content_type=''):
    """Detect wrong gateway base URL / missing route (fail fast, do NOT rotate fallback models)."""
    if status_code != 404:
        return False
    ct = (content_type or '').lower()
    low = (err_text or '').strip().lower()
    if 'text/html' in ct or low.startswith(('<!doctype', '<html')):
        return True
    return any(tok in low for tok in ('cannot post', 'cannot get', 'route not found', 'page not found', 'this page could not be found'))


def _is_model_unsupported_error(status_code, err_text, content_type=''):
    if _is_endpoint_not_found(status_code, err_text, content_type=content_type):
        return False
    low = (err_text or '').lower()
    if status_code == 404:
        return True
    if status_code == 400 and any(tok in low for tok in ('model', 'not found', 'not supported', 'unknown model', 'invalid model')):
        return True
    return any(tok in low for tok in ('model_not_found', 'no longer available', 'unsupported model'))


def _gateway_endpoint(base_url, suffix):
    clean = _validate_base_url(base_url)
    return f"{clean}/{suffix.lstrip('/')}"


def _sanitize_schema_node(node):
    """Strip empty-string enum entries rejected by Gemini native function_declarations via OpenAI->Gemini gateways."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == 'enum' and isinstance(v, list):
                cleaned = [item for item in v if item or not isinstance(item, str)]
                if cleaned:
                    out[k] = cleaned
            else:
                out[k] = _sanitize_schema_node(v)
        return out
    if isinstance(node, list):
        return [_sanitize_schema_node(item) for item in node]
    return node


def _sanitize_tools_for_gateway(tools):
    if not tools:
        return tools
    return _sanitize_schema_node(copy.deepcopy(tools))


def _error_message_for_code(code):
    messages = {
        'disabled': _('Kết nối AI đang tắt theo cấu hình hệ thống.'),
        'disabled_dev': _('Tích hợp AI ngoài đang bị khóa ở môi trường DEV/REVIEW (neutralized).'),
        'not_configured': _('Chưa hoàn tất cấu hình địa chỉ cổng hoặc khóa truy cập dịch vụ AI.'),
        'model_unconfigured': _('Chưa cấu hình mô hình AI hợp lệ.'),
        'auth_failed': _('Xác thực cổng AI thất bại (khóa không hợp lệ hoặc không có quyền). Vui lòng kiểm tra khóa trên máy chủ.'),
        'endpoint_not_found': _('Đường dẫn cổng kết nối AI không đúng (HTTP 404 không tìm thấy endpoint). Vui lòng kiểm tra lại Base URL.'),
        'model_unsupported': _('Model AI đã cấu hình không tồn tại hoặc không được cổng kết nối hỗ trợ.'),
        'timeout': _('Quá thời gian chờ phản hồi từ dịch vụ AI. Vui lòng thử lại sau ít giây.'),
        'network_error': _('Backend không kết nối được mạng tới cổng dịch vụ AI. Vui lòng kiểm tra dịch vụ gateway trên máy chủ.'),
        'rate_limited': _('Dịch vụ AI tạm thời bị giới hạn tần suất hoặc hết hạn mức (HTTP 429). Vui lòng thử lại sau.'),
        'upstream_unavailable': _('Cổng dịch vụ AI hoặc nhà cung cấp phía sau đang gặp sự cố tạm thời.'),
        'invalid_json': _('Cổng AI trả về dữ liệu không đúng chuẩn JSON (kiểm tra lại Base URL hoặc chế độ phản hồi).'),
        'empty_choices': _('Dịch vụ AI không trả về nội dung phản hồi hợp lệ.'),
        'bad_request': _('Yêu cầu gửi tới cổng AI không được chấp nhận (HTTP 400).'),
    }
    return messages.get(
        code,
        _('Trợ lý AI tạm thời quá tải hoặc gián đoạn kết nối. Hệ thống vẫn tra cứu dữ liệu trực tiếp bình thường.'),
    )


class TpAiAssistantGateway(models.AbstractModel):
    _inherit = 'tp.ai.assistant'

    @api.model
    def _tp_http_session(self):
        return requests

    @api.model
    def _tp_check_ai_not_neutralized(self):
        Param = self.env['ir.config_parameter'].sudo()
        if (Param.get_param('tp_ai.allow_dev_sandbox') or '').strip().lower() in ('1', 'true', 'yes'):
            return
        err_code = 'disabled_dev'
        if (os.environ.get('TP_ENV_MODE') or '').strip().lower() in ('dev', 'review', 'dev_review', 'staging'):
            raise AiGatewayError(err_code, _('Tích hợp AI ngoài đã mặc định tắt trên môi trường DEV/REVIEW để tránh dùng khóa production hoặc phát sinh chi phí.'))
        if (Param.get_param('tp_ai.neutralized') or '').strip().lower() in ('1', 'true', 'yes'):
            raise AiGatewayError(err_code, _('Tích hợp AI ngoài đã mặc định tắt trên cơ sở dữ liệu thử nghiệm (neutralized).'))
        if not config.get('test_enable') and (Param.get_param('database.is_neutralized') or '').strip().lower() in ('1', 'true', 'yes'):
            raise AiGatewayError(err_code, _('Tích hợp AI ngoài đã mặc định tắt trên cơ sở dữ liệu thử nghiệm (neutralized).'))

    @api.model
    def _tp_gateway_models(self):
        """Query gateway /models cleanly from backend only (never from browser)."""
        self._tp_check_ai_not_neutralized()
        cfg = self._tp_runtime_config()
        if not cfg['base_url'] or not cfg['api_key']:
            err_code = 'not_configured'
            raise AiGatewayError(err_code, _error_message_for_code(err_code))
        url = _gateway_endpoint(cfg['base_url'], '/models')
        headers = {'Authorization': f"Bearer {cfg['api_key']}"}
        try:
            resp = self._tp_http_session().get(url, headers=headers, timeout=cfg['timeout_seconds'])
        except requests.Timeout:
            err_code = 'timeout'
            raise AiGatewayError(err_code, _error_message_for_code(err_code)) from None
        except requests.RequestException:
            err_code = 'network_error'
            raise AiGatewayError(err_code, _error_message_for_code(err_code)) from None
        if resp.status_code in (401, 403):
            err_code = 'auth_failed'
            raise AiGatewayError(err_code, _error_message_for_code(err_code), http_status=resp.status_code)
        if resp.status_code == 404:
            err_code = 'endpoint_not_found'
            raise AiGatewayError(err_code, _error_message_for_code(err_code), http_status=resp.status_code)
        if resp.status_code == 429:
            err_code = 'rate_limited'
            raise AiGatewayError(err_code, _error_message_for_code(err_code), http_status=resp.status_code)
        if resp.status_code >= 500:
            err_code = 'upstream_unavailable'
            raise AiGatewayError(err_code, _error_message_for_code(err_code), http_status=resp.status_code)
        if not resp.ok:
            err_code = 'gateway_error'
            raise AiGatewayError(err_code, _('Dịch vụ AI tạm thời không trả được danh sách mô hình.'), http_status=resp.status_code)
        try:
            data = resp.json() if resp.content else {}
        except ValueError:
            err_code = 'invalid_json'
            raise AiGatewayError(err_code, _error_message_for_code(err_code), http_status=resp.status_code) from None
        raw_items = data.get('data') or data.get('models') or []
        models_out = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            raw_id = item.get('id') or item.get('name') or ''
            if raw_id.startswith('models/'):
                raw_id = raw_id[len('models/'):]
            if raw_id:
                models_out.append({
                    'id': raw_id,
                    'display_name': item.get('displayName') or raw_id,
                })
        return models_out

    @api.model
    def _tp_gateway_chat_once(self, cfg, model_id, messages, tools=None, max_tokens=1400):
        """Perform a single OpenAI-compatible POST /chat/completions request using header auth."""
        self._tp_check_ai_not_neutralized()
        url = _gateway_endpoint(cfg['base_url'], '/chat/completions')
        headers = {
            'Authorization': f"Bearer {cfg['api_key']}",
            'Content-Type': 'application/json',
        }
        payload = {
            'model': model_id,
            'messages': messages,
            'temperature': 0.1,
            'max_tokens': max_tokens,
            'stream': False,
        }
        if tools:
            payload['tools'] = _sanitize_tools_for_gateway(tools)
            payload['tool_choice'] = 'auto'
        return self._tp_http_session().post(
            url,
            headers=headers,
            json=payload,
            timeout=cfg['timeout_seconds'],
        )

    @api.model
    def _tp_gateway_complete(self, messages, tools=None, surface='hr', max_tokens=1400):
        """Execute completion with strict model allowlist, no 401/403 retry loops, bounded 429/5xx retry and single verified fallback."""
        self._tp_check_ai_not_neutralized()
        cfg = self._tp_runtime_config()
        if not cfg['enabled']:
            err_code = 'disabled'
            raise AiGatewayError(err_code, _error_message_for_code(err_code))
        if not cfg['base_url'] or not cfg['api_key']:
            err_code = 'not_configured'
            raise AiGatewayError(err_code, _error_message_for_code(err_code))

        candidate_models = []
        for candidate in (cfg['model_primary'], cfg['model_fallback']):
            if candidate and candidate not in candidate_models:
                candidate_models.append(candidate)
        if not candidate_models:
            err_code = 'model_unconfigured'
            raise AiGatewayError(err_code, _error_message_for_code(err_code))

        allowed_set = set(candidate_models)
        t0 = time.monotonic()
        attempt_count = 0
        fallback_used = False
        last_status = 0
        last_code = 'gateway_error'

        for idx, model_id in enumerate(candidate_models):
            if model_id not in allowed_set:
                continue
            if idx > 0:
                fallback_used = True

            # Bounded: max 1 short retry on transient 429/5xx/network timeout per model, ZERO retry on 401/403 or 404.
            for sub_attempt in range(2):
                attempt_count += 1
                try:
                    resp = self._tp_gateway_chat_once(cfg, model_id, messages, tools=tools, max_tokens=max_tokens)
                    last_status = int(resp.status_code or 0)
                except requests.Timeout:
                    last_code = 'timeout'
                    if sub_attempt == 0:
                        time.sleep(0.35)
                        continue
                    break
                except requests.RequestException:
                    last_code = 'network_error'
                    if sub_attempt == 0:
                        time.sleep(0.35)
                        continue
                    break

                if resp.ok:
                    try:
                        data = resp.json()
                    except ValueError:
                        last_code = 'invalid_json'
                        break
                    choices = data.get('choices') or []
                    if not choices or not isinstance(choices[0], dict):
                        last_code = 'empty_choices'
                        break
                    usage = data.get('usage') or {}
                    return {
                        'message': choices[0].get('message') or {},
                        'finish_reason': choices[0].get('finish_reason') or '',
                        'requested_model': model_id,
                        'response_model': str(data.get('model') or ''),
                        'fallback_used': fallback_used,
                        'attempt_count': attempt_count,
                        'http_status': last_status,
                        'duration_ms': int((time.monotonic() - t0) * 1000),
                        'prompt_tokens': int(usage.get('prompt_tokens') or 0),
                        'completion_tokens': int(usage.get('completion_tokens') or 0),
                    }

                err_snippet = ''
                resp_ct = ''
                try:
                    err_snippet = resp.text[:400]
                except (AttributeError, UnicodeDecodeError, ValueError):
                    err_snippet = ''
                try:
                    resp_ct = (getattr(resp, 'headers', None) or {}).get('Content-Type', '')
                except AttributeError:
                    resp_ct = ''

                if resp.status_code in (401, 403):
                    # Authentication / credential issue: NEVER retry or rotate models in a loop.
                    err_code = 'auth_failed'
                    raise AiGatewayError(
                        err_code,
                        _error_message_for_code(err_code),
                        http_status=last_status,
                        requested_model=model_id,
                        attempt_count=attempt_count,
                        fallback_used=fallback_used,
                    )

                if _is_endpoint_not_found(resp.status_code, err_snippet, content_type=resp_ct):
                    # Wrong gateway URL / route: fail fast, do NOT waste time on fallback model.
                    err_code = 'endpoint_not_found'
                    raise AiGatewayError(
                        err_code,
                        _error_message_for_code(err_code),
                        http_status=last_status,
                        requested_model=model_id,
                        attempt_count=attempt_count,
                        fallback_used=fallback_used,
                    )

                if _is_model_unsupported_error(resp.status_code, err_snippet, content_type=resp_ct):
                    last_code = 'model_unsupported'
                    break  # immediately fall back to candidate #2 if available

                if resp.status_code == 429 or resp.status_code >= 500:
                    last_code = 'rate_limited' if resp.status_code == 429 else 'upstream_unavailable'
                    if sub_attempt == 0:
                        time.sleep(0.4)
                        continue
                    break

                # Other 4xx payload error: do not retry blindly
                last_code = 'bad_request'
                break

        raise AiGatewayError(
            last_code,
            _error_message_for_code(last_code),
            http_status=last_status,
            requested_model=candidate_models[-1],
            attempt_count=attempt_count,
            fallback_used=fallback_used,
        )

    @api.model
    def tp_test_ai_gateway(self):
        """System Admin ONLY: run safe non-HR technical connectivity smoke test with step-level diagnostics."""
        self._tp_require_original_admin()
        req_id = f'test-{uuid.uuid4().hex[:10]}'
        now_dt = fields.Datetime.now()
        checked_at = fields.Datetime.context_timestamp(self.with_context(tz=DEFAULT_TZ), now_dt).strftime('%H:%M:%S %d/%m/%Y')
        cfg = self._tp_runtime_config()
        t0 = time.monotonic()
        try:
            res = self._tp_gateway_complete(
                [{'role': 'user', 'content': 'Trả lời ngắn gọn bằng đúng một từ: OK'}],
                tools=None,
                surface='admin_test',
                max_tokens=128,
            )
            self._tp_log_ai_audit(
                request_id=req_id,
                surface='admin_test',
                requested_model=res['requested_model'],
                response_model=res['response_model'],
                fallback_used=res['fallback_used'],
                attempt_count=res['attempt_count'],
                http_status=res['http_status'],
                duration_ms=res['duration_ms'],
                tool_names=[],
                success=True,
                error_code='',
                prompt_tokens=res['prompt_tokens'],
                completion_tokens=res['completion_tokens'],
            )
            return {
                'ok': True,
                'request_id': req_id,
                'checked_at': checked_at,
                'http_status': res['http_status'],
                'requested_model': res['requested_model'],
                'response_model': res['response_model'],
                'fallback_used': res['fallback_used'],
                'attempt_count': res['attempt_count'],
                'duration_ms': res['duration_ms'],
                'reply_preview': sanitize_public_text(res['message'].get('content') or '')[:80],
                'checks': {
                    'has_key': bool(cfg['api_key']),
                    'runtime_source': cfg['sources']['api_key'],
                    'base_url_source': cfg['sources']['base_url'],
                    'network_ok': True,
                    'auth_ok': True,
                    'model_ok': True,
                },
            }
        except AiGatewayError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            self._tp_log_ai_audit(
                request_id=req_id,
                surface='admin_test',
                requested_model=exc.requested_model,
                response_model='',
                fallback_used=exc.fallback_used,
                attempt_count=exc.attempt_count,
                http_status=exc.http_status,
                duration_ms=duration_ms,
                tool_names=[],
                success=False,
                error_code=exc.code,
            )
            precheck_codes = ('disabled', 'disabled_dev', 'not_configured', 'model_unconfigured')
            if exc.code in precheck_codes:
                net_ok, auth_ok, mod_ok = None, None, None
            elif exc.code in ('network_error', 'timeout'):
                net_ok, auth_ok, mod_ok = False, None, None
            elif exc.code == 'auth_failed':
                net_ok, auth_ok, mod_ok = True, False, None
            elif exc.code in ('endpoint_not_found', 'invalid_json'):
                net_ok, auth_ok, mod_ok = True, None, False
            elif exc.code in ('model_unsupported', 'empty_choices'):
                net_ok, auth_ok, mod_ok = True, True, False
            else:
                net_ok, auth_ok, mod_ok = True, True, False
            return {
                'ok': False,
                'request_id': req_id,
                'checked_at': checked_at,
                'requested_model': exc.requested_model,
                'response_model': '',
                'fallback_used': exc.fallback_used,
                'attempt_count': exc.attempt_count,
                'duration_ms': duration_ms,
                'error_code': exc.code,
                'http_status': exc.http_status,
                'message': str(exc),
                'checks': {
                    'has_key': bool(cfg['api_key']),
                    'runtime_source': cfg['sources']['api_key'],
                    'base_url_source': cfg['sources']['base_url'],
                    'network_ok': net_ok,
                    'auth_ok': auth_ok,
                    'model_ok': mod_ok,
                },
            }

    @api.model
    def tp_list_gateway_models(self):
        """System Admin ONLY: inspect available models returned by configured gateway."""
        self._tp_require_original_admin()
        try:
            return {'ok': True, 'models': self._tp_gateway_models()}
        except AiGatewayError as exc:
            return {'ok': False, 'models': [], 'error_code': exc.code, 'http_status': exc.http_status, 'message': str(exc)}
