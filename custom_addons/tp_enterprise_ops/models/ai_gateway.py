# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
"""Backend OpenAI-compatible AI gateway client, retry/fallback policy, and response sanitizer."""
import os
import re
import time
import uuid

import requests

from odoo import _, api, models
from odoo.tools import config

_SAFE_LEAK_PATTERNS = (
    (re.compile(r'\b9\s*router\b', re.I), 'hệ thống điều phối'),
    (re.compile(r'\bomniroute\b', re.I), 'hệ thống điều phối'),
    (re.compile(r'https?://[^\s\)\]]*generativelanguage\.googleapis\.com[^\s\)\]]*', re.I), '[địa chỉ dịch vụ nội bộ]'),
    (re.compile(r'https?://[^\s\)\]]*aiplatform\.googleapis\.com[^\s\)\]]*', re.I), '[địa chỉ dịch vụ nội bộ]'),
    (re.compile(r'https?://localhost:20128[^\s\)\]]*', re.I), '[địa chỉ nội bộ]'),
    (re.compile(r'\bgenerativelanguage\.googleapis\.com\b', re.I), 'dịch vụ AI'),
    (re.compile(r'\baiplatform\.googleapis\.com\b', re.I), 'dịch vụ AI'),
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


def _is_model_unsupported_error(status_code, err_text):
    if status_code == 404:
        return True
    low = (err_text or '').lower()
    if status_code == 400 and any(tok in low for tok in ('model', 'not found', 'not supported', 'unknown model', 'invalid model')):
        return True
    return any(tok in low for tok in ('model_not_found', 'no longer available', 'unsupported model'))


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
            raise AiGatewayError(err_code, _('Chưa cấu hình đầy đủ địa chỉ hoặc khóa kết nối dịch vụ AI.'))
        url = f"{cfg['base_url']}/models"
        headers = {'Authorization': f"Bearer {cfg['api_key']}"}
        try:
            resp = self._tp_http_session().get(url, headers=headers, timeout=cfg['timeout_seconds'])
        except requests.RequestException:
            err_code = 'network_error'
            raise AiGatewayError(err_code, _('Không kết nối được tới dịch vụ AI bên ngoài.')) from None
        if resp.status_code in (401, 403):
            err_code = 'auth_failed'
            raise AiGatewayError(err_code, _('Khóa kết nối dịch vụ AI không hợp lệ hoặc bị từ chối.'), http_status=resp.status_code)
        if not resp.ok:
            err_code = 'gateway_error'
            raise AiGatewayError(err_code, _('Dịch vụ AI tạm thời không trả được danh sách mô hình.'), http_status=resp.status_code)
        data = resp.json() if resp.content else {}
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
        url = f"{cfg['base_url']}/chat/completions"
        headers = {
            'Authorization': f"Bearer {cfg['api_key']}",
            'Content-Type': 'application/json',
        }
        payload = {
            'model': model_id,
            'messages': messages,
            'temperature': 0.1,
            'max_tokens': max_tokens,
        }
        if tools:
            payload['tools'] = tools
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
        cfg = self._tp_runtime_config()
        if not cfg['enabled']:
            err_code = 'disabled'
            raise AiGatewayError(err_code, _('Kết nối AI đang tắt theo cấu hình hệ thống.'))
        if not cfg['base_url'] or not cfg['api_key']:
            err_code = 'not_configured'
            raise AiGatewayError(err_code, _('Chưa hoàn tất cấu hình kết nối dịch vụ AI.'))

        candidate_models = []
        for candidate in (cfg['model_primary'], cfg['model_fallback']):
            if candidate and candidate not in candidate_models:
                candidate_models.append(candidate)
        if not candidate_models:
            err_code = 'model_unconfigured'
            raise AiGatewayError(err_code, _('Chưa cấu hình mô hình AI hợp lệ.'))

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
                try:
                    err_snippet = resp.text[:400]
                except (AttributeError, UnicodeDecodeError, ValueError):
                    err_snippet = ''

                if resp.status_code in (401, 403):
                    # Authentication / credential issue: NEVER retry or rotate models in a loop.
                    err_code = 'auth_failed'
                    raise AiGatewayError(
                        err_code,
                        _('Dịch vụ Trợ lý AI tạm chưa sẵn sàng do cấu hình xác thực. Vui lòng liên hệ Quản trị hệ thống.'),
                        http_status=last_status,
                        requested_model=model_id,
                        attempt_count=attempt_count,
                        fallback_used=fallback_used,
                    )

                if _is_model_unsupported_error(resp.status_code, err_snippet):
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
            _('Trợ lý AI tạm thời quá tải hoặc gián đoạn kết nối. Hệ thống vẫn tra cứu dữ liệu trực tiếp bình thường.'),
            http_status=last_status,
            requested_model=candidate_models[-1],
            attempt_count=attempt_count,
            fallback_used=fallback_used,
        )

    @api.model
    def tp_test_ai_gateway(self):
        """Original Admin ONLY: run safe non-HR technical connectivity smoke test."""
        self._tp_require_original_admin()
        req_id = f'test-{uuid.uuid4().hex[:10]}'
        t0 = time.monotonic()
        try:
            res = self._tp_gateway_complete(
                [{'role': 'user', 'content': 'Trả lời ngắn gọn bằng một từ: OK'}],
                tools=None,
                surface='admin_test',
                max_tokens=24,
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
                'requested_model': res['requested_model'],
                'response_model': res['response_model'],
                'fallback_used': res['fallback_used'],
                'attempt_count': res['attempt_count'],
                'duration_ms': res['duration_ms'],
                'reply_preview': sanitize_public_text(res['message'].get('content') or '')[:80],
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
            return {
                'ok': False,
                'requested_model': exc.requested_model,
                'response_model': '',
                'fallback_used': exc.fallback_used,
                'attempt_count': exc.attempt_count,
                'duration_ms': duration_ms,
                'error_code': exc.code,
                'http_status': exc.http_status,
                'message': str(exc),
            }

    @api.model
    def tp_list_gateway_models(self):
        """Original Admin ONLY: inspect available models returned by configured gateway."""
        self._tp_require_original_admin()
        try:
            return {'ok': True, 'models': self._tp_gateway_models()}
        except AiGatewayError as exc:
            return {'ok': False, 'models': [], 'error_code': exc.code, 'message': str(exc)}
