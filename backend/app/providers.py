"""服务端文本与视觉模型接入。"""
import base64
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib import error, request
from urllib.parse import urlsplit


def load_environment():
    if os.getenv('QJQN_OFFLINE_DEMO') == '1':
        for name in (
            'TOKENHUB_API_KEY', 'TENCENTCLOUD_SECRET_ID', 'TENCENTCLOUD_SECRET_KEY',
            'TRIPO_API_KEY', 'GEMINI_API_KEY', 'ATRIA_API_KEY', 'VISION_CHAT_API_KEY', 'OPENAI_API_KEY',
            'HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN',
        ):
            os.environ.pop(name, None)
        return
    path = Path(__file__).resolve().parents[1] / '.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                name, value = line.split('=', 1)
                os.environ.setdefault(name.strip(), value.strip().strip('\"\''))


load_environment()


class ProviderError(RuntimeError):
    pass


class ProviderFormatError(ProviderError):
    """The service responded but did not supply the requested object."""


class ProviderNotConfigured(ProviderError):
    pass


class ProviderHTTPError(ProviderError):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise error.HTTPError(req.full_url, code, '接口发生重定向', headers, fp)


def post_json(url, body, headers, secret, timeout=180):
    if not secret:
        raise ProviderNotConfigured('模型服务尚未配置密钥')
    req = request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST',
        headers={'Content-Type': 'application/json', 'Accept': 'application/json',
                 'User-Agent': 'QiJianQianNian/1.0', **headers},
    )
    try:
        with request.build_opener(NoRedirect).open(req, timeout=timeout) as response:
            return json.load(response)
    except error.HTTPError as exc:
        with exc:
            if exc.code == 405:
                raise ProviderHTTPError(exc.code, '模型服务返回 405。请核对模型服务的 API 地址。') from None
            message = ''
            content_type = exc.headers.get_content_type() if exc.headers else ''
            if content_type == 'application/json' or content_type.endswith('+json'):
                message = exc.read(4096).decode('utf-8', errors='replace').replace(secret, '[redacted]')
        detail = f'：{message[:240]}' if message else ''
        raise ProviderHTTPError(exc.code, f'模型服务返回 {exc.code}{detail}') from None
    except (error.URLError, TimeoutError, OSError) as exc:
        raise ProviderError(f'模型服务连接失败：{str(exc).replace(secret, "[redacted]")[:200]}') from None
    except (ValueError, KeyError, IndexError):
        raise ProviderError('模型服务返回格式无法解析') from None


def parse_object(text):
    if not isinstance(text, str):
        raise ProviderFormatError('视觉服务未返回有效 JSON')
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
    if fenced := re.search(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```', text, flags=re.IGNORECASE | re.DOTALL):
        text = fenced.group(1).strip()
    try:
        result = json.loads(text)
    except ValueError:
        raise ProviderFormatError('视觉服务未返回有效 JSON') from None
    if not isinstance(result, dict):
        raise ProviderFormatError('视觉服务返回值必须为对象')
    return result


def _local_chat_config():
    if os.getenv('QJQN_OFFLINE_DEMO') != '1':
        return None
    url = os.getenv('QJQN_LOCAL_VISION_URL', '')
    model = os.getenv('QJQN_LOCAL_VISION_MODEL', '').strip()
    parsed = urlsplit(url)
    if (model and parsed.scheme == 'http' and parsed.hostname == '127.0.0.1' and parsed.path.rstrip('/') == '/v1'
            and not (parsed.username or parsed.password or parsed.query or parsed.fragment)):
        return url.rstrip('/'), model
    return None


def _vision_chat_config():
    base = os.getenv('VISION_CHAT_BASE_URL', '').strip().rstrip('/')
    model = os.getenv('VISION_CHAT_MODEL', '').strip()
    key = os.getenv('VISION_CHAT_API_KEY', '').strip()
    return (base, model, key) if base or model or key else None


def _chat_message(messages, max_tokens, tools=None, *, vision=False, json_mode=False):
    local = _local_chat_config()
    if os.getenv('QJQN_OFFLINE_DEMO') == '1' and local is None:
        raise ProviderNotConfigured('本地视觉服务未配置')
    dedicated = _vision_chat_config() if vision and not local else None
    if local:
        base, model = local
        key = 'local-only'
    elif dedicated:
        base, model, key = dedicated
        if not all(dedicated):
            raise ProviderNotConfigured('请完整配置独立视觉服务的地址、模型和密钥')
    else:
        base = os.environ.get('ATRIA_BASE_URL', 'https://api.atria-asi.ai/v1').rstrip('/')
        model = os.environ.get('ATRIA_MODEL', 'Atria-Dawn-Preview')
        key = os.environ.get('ATRIA_API_KEY', '')
    body = {
        'model': model,
        'messages': messages, 'max_completion_tokens': max_tokens,
    }
    if tools:
        body.update(tools=[{'type': 'function', 'function': tool} for tool in tools], parallel_tool_calls=False)
    if json_mode and dedicated:
        body['response_format'] = {'type': 'json_object'}
        try:
            json_tokens = int(os.environ.get('VISION_CHAT_JSON_TOKENS') or '6144')
            if json_tokens <= 0:
                raise ValueError()
        except ValueError:
            raise ProviderError('VISION_CHAT_JSON_TOKENS 必须是正整数') from None
        # Some multimodal models count reasoning and the JSON result against
        # the same output budget. Native function calls keep their usual limit.
        body['max_completion_tokens'] = max(max_tokens, json_tokens)
    reasoning_effort = '' if dedicated else os.environ.get('ATRIA_REASONING_EFFORT', '').strip()
    if reasoning_effort:
        body['reasoning_effort'] = reasoning_effort
    timeout_setting = 'VISION_CHAT_TIMEOUT_SECONDS' if dedicated else 'ATRIA_TIMEOUT_SECONDS'
    try:
        timeout = int(os.environ.get(timeout_setting) or '180')
        if timeout <= 0:
            raise ValueError()
    except ValueError:
        raise ProviderError(f'{timeout_setting} 必须是正整数') from None
    url = f'{base}/chat/completions'
    headers = {'Authorization': f'Bearer {key}'}
    try:
        result = post_json(url, body, headers, key, timeout=timeout)
    except ProviderHTTPError as exc:
        if 'response_format' not in body or exc.status_code not in {400, 422, 501}:
            raise
        body.pop('response_format')
        result = post_json(url, body, headers, key, timeout=timeout)
    try:
        return result['choices'][0]['message']
    except (KeyError, IndexError, TypeError):
        raise ProviderError('模型服务未返回消息') from None


def _chat_completion(messages, max_tokens, empty_response_error, *, vision=False):
    try:
        content = _chat_message(messages, max_tokens, vision=vision, json_mode=vision)['content']
        if not isinstance(content, str) or not content.strip():
            raise ValueError()
        return content.strip()
    except (KeyError, IndexError, TypeError, ValueError):
        raise ProviderError(empty_response_error) from None


def text_completion(messages, max_tokens=1600):
    return _chat_completion(messages, max_tokens, '文本服务没有返回回答正文')


def _uses_chat_vision():
    return os.environ.get('QJQN_VISION_PROVIDER', 'gemini').strip().lower() == 'chat-completions'


def vision_completion(image_bytes, mime_type, prompt):
    encoded_image = base64.b64encode(image_bytes).decode('ascii')
    if _local_chat_config() or _uses_chat_vision():
        content = [
            {'type': 'text', 'text': prompt + '\n仅返回 JSON 对象。'},
            {'type': 'image_url', 'image_url': {'url': f'data:{mime_type};base64,{encoded_image}'}},
        ]
        response = _chat_completion(
            [{'role': 'user', 'content': content}], 2048, '视觉服务没有返回识别正文', vision=True,
        )
        return parse_object(response)

    key = os.environ.get('GEMINI_API_KEY', '')
    base = os.environ.get('GOOGLE_GEMINI_BASE_URL', 'https://generativelanguage.googleapis.com').rstrip('/')
    model = os.environ.get('GEMINI_MODEL', 'gemini-3.8-flash')
    result = post_json(f'{base}/v1beta/models/{model}:generateContent', {
        'contents': [{'role': 'user', 'parts': [{'text': prompt}, {
            'inlineData': {'mimeType': mime_type, 'data': encoded_image},
        }]}], 'generationConfig': {'maxOutputTokens': 2048, 'responseMimeType': 'application/json'},
    }, {'x-goog-api-key': key}, key)
    try:
        parts = result['candidates'][0]['content']['parts']
        content = ''.join(p.get('text', '') for p in parts if not p.get('thought'))
        return parse_object(content)
    except (KeyError, IndexError, TypeError):
        raise ProviderError('视觉服务没有返回识别正文') from None


def provider_status():
    if os.getenv('QJQN_OFFLINE_DEMO') == '1':
        local = _local_chat_config()
        return {'textConfigured': bool(local), 'visionConfigured': bool(local),
                'visionLocal': bool(local), 'vlmProvider': 'chat-completions' if local else None,
                'textModel': local[1] if local else None, 'visionModel': local[1] if local else None}
    text_configured = bool(os.environ.get('ATRIA_API_KEY'))
    text_model = os.environ.get('ATRIA_MODEL', 'Atria-Dawn-Preview')
    chat_vision = _uses_chat_vision()
    dedicated = _vision_chat_config() if chat_vision else None
    vision_base = dedicated[0] if dedicated else os.environ.get(
        'ATRIA_BASE_URL' if chat_vision else 'GOOGLE_GEMINI_BASE_URL', '')
    vision_configured = all(dedicated) if dedicated else (
        text_configured if chat_vision else bool(os.environ.get('GEMINI_API_KEY')))
    vision_model = dedicated[1] if dedicated else (
        text_model if chat_vision else os.environ.get('GEMINI_MODEL', 'gemini-3.8-flash'))
    return {
        'textConfigured': text_configured,
        'visionConfigured': vision_configured,
        'visionLocal': urlsplit(vision_base).hostname in {'localhost', '127.0.0.1', '::1'},
        'textModel': text_model,
        'visionModel': vision_model,
        'vlmProvider': 'chat-completions' if chat_vision else 'gemini',
    }


@dataclass(frozen=True)
class AgentStepResult:
    thought: str
    tool_calls: list
    final_json: dict | None
    native_parts: list | None = None


def _visual_parts(content):
    if isinstance(content, str):
        return [{'text': content}]
    parts = []
    for item in content or ():
        if item['type'] == 'text':
            parts.append({'text': item['text']})
        elif item['type'] == 'image_url':
            mime, encoded = item['image_url']['url'].removeprefix('data:').split(';base64,', 1)
            parts.append({'inlineData': {'mimeType': mime, 'data': encoded}})
    return parts


def _gemini_messages(messages, native):
    contents, system = [], []
    for message in messages:
        role = message['role']
        parts = _visual_parts(message.get('content'))
        if role == 'system':
            system.extend(parts)
            continue
        if role == 'assistant' and native and message.get('_gemini_parts'):
            parts = message['_gemini_parts']
        elif role == 'assistant' and message.get('tool_calls'):
            parts = [{'text': json.dumps({'tool': call['function']['name'], 'args': call['function']['arguments']},
                                         ensure_ascii=False)} for call in message['tool_calls']]
        elif role == 'tool' and native and message.get('_gemini_response'):
            parts = [{'functionResponse': message['_gemini_response']}]
        elif role == 'tool':
            parts = [{'text': '工具结果：' + message['content']}]
        contents.append({'role': 'model' if role == 'assistant' else 'user', 'parts': parts})
    return contents, system


def _chat_agent_step(messages, tools, max_tokens):
    clean = [{k: v for k, v in message.items() if not k.startswith('_')} for message in messages]
    json_history = any(call.get('id', '').startswith('json-') for message in clean
                       for call in message.get('tool_calls', ()))
    if tools and not json_history:
        try:
            message = _chat_message(clean, max(max_tokens, 4096), tools, vision=True)
        except ProviderHTTPError as exc:
            if exc.status_code not in {400, 405, 422, 501}:
                raise
        else:
            calls = message.get('tool_calls') or []
            if calls:
                return AgentStepResult(message.get('content') or '', calls, None)
            try:
                return _json_agent_result(message.get('content'))
            except ProviderError:
                pass

    instruction = '只输出一个有效 JSON 对象。'
    if tools:
        instruction += '使用 {"tool":"工具名称","args":{}} 调用单个工具。可用工具：' + json.dumps(tools, ensure_ascii=False)
    protocol = [{'role': 'system', 'content': instruction}]
    for message in clean:
        if message.get('tool_calls'):
            calls = [{'tool': call['function']['name'], 'args': call['function']['arguments']}
                     for call in message['tool_calls']]
            protocol.append({'role': 'assistant', 'content': json.dumps(calls, ensure_ascii=False)})
        elif message['role'] == 'tool':
            protocol.append({'role': 'user', 'content': '工具结果：' + message['content']})
        else:
            protocol.append(message)
    reply = _chat_message(protocol, max_tokens, vision=True, json_mode=True)
    return _json_agent_result(reply.get('content'))


def vision_agent_step(messages, tools, max_tokens=2048):
    if _local_chat_config() or _uses_chat_vision():
        return _chat_agent_step(messages, tools, max_tokens)

    key = os.getenv('GEMINI_API_KEY', '')
    base = os.getenv('GOOGLE_GEMINI_BASE_URL', 'https://generativelanguage.googleapis.com').rstrip('/')
    model = os.getenv('GEMINI_MODEL', 'gemini-3.8-flash')

    def send(native):
        native = native and not any(message.get('_json_tool_protocol') for message in messages)
        contents, system = _gemini_messages(messages, native)
        body = {'contents': contents, 'generationConfig': {'maxOutputTokens': max_tokens}}
        if native:
            body['tools'] = [{'functionDeclarations': tools}]
        else:
            body['generationConfig']['responseMimeType'] = 'application/json'
            if tools:
                system.append({'text': '只返回 JSON 对象 {"thought":"简短操作说明","tool":"工具名称","args":{}}。可用工具：'
                                      + json.dumps(tools, ensure_ascii=False)})
        if system:
            body['systemInstruction'] = {'parts': system}
        result = post_json(f'{base}/v1beta/models/{model}:generateContent', body, {'x-goog-api-key': key}, key)
        try:
            return result['candidates'][0]['content']['parts']
        except (KeyError, IndexError, TypeError):
            raise ProviderError('Gemini 未返回视觉导演结果') from None

    try:
        parts = send(bool(tools))
    except ProviderHTTPError as exc:
        if not tools or exc.status_code not in {400, 405, 422, 501}:
            raise
        parts = send(False)
    calls = []
    for part in parts:
        if call := part.get('functionCall'):
            calls.append({'id': call.get('id') or f'gemini-{len(calls)}', 'type': 'function',
                          'function': {'name': call['name'], 'arguments': json.dumps(call.get('args', {}))}})
    content = ''.join(part.get('text', '') for part in parts if not part.get('thought'))
    if calls:
        return AgentStepResult(content, calls, None, parts)
    try:
        return _json_agent_result(content)
    except ProviderError:
        if not tools:
            raise
        return _json_agent_result(''.join(part.get('text', '') for part in send(False) if not part.get('thought')))


def _json_agent_result(content):
    payload = parse_object(content)
    if isinstance(payload.get('tool'), str):
        call = {'id': 'json-tool', 'type': 'function',
                'function': {'name': payload['tool'], 'arguments': json.dumps(payload.get('args', {}))}}
        return AgentStepResult(str(payload.get('thought', '')), [call], None)
    return AgentStepResult('', [], payload)


def redact_secrets(value):
    text = str(value)
    for name in ('GEMINI_API_KEY', 'ATRIA_API_KEY', 'VISION_CHAT_API_KEY', 'OPENAI_API_KEY', 'TOKENHUB_API_KEY', 'TRIPO_API_KEY',
                 'TENCENTCLOUD_SECRET_ID', 'TENCENTCLOUD_SECRET_KEY', 'TENCENTCLOUD_SESSION_TOKEN'):
        if secret := os.getenv(name):
            text = text.replace(secret, '[redacted]')
    return text
