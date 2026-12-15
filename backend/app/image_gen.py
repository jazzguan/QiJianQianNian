"""Reference image generation across Gemini, GPT Image and TokenHub."""
import base64
import io
import os
from dataclasses import dataclass

import httpx
from PIL import Image

from . import tokenhub_image_engine
from .cloud_3d import download_asset, request_error
from .providers import ProviderError, ProviderHTTPError, ProviderNotConfigured, post_json


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    hosted_url: str | None
    provider: str
    model: str


def _models():
    return {
        'gemini': os.getenv('QJQN_GEMINI_IMAGE_MODEL', 'gemini-2.5-flash-image'),
        'openai': os.getenv('QJQN_OPENAI_IMAGE_MODEL', 'gpt-image-1'),
        'tokenhub': os.getenv('QJQN_TOKENHUB_IMAGE_MODEL', tokenhub_image_engine.MODEL),
    }


def _available():
    if os.getenv('QJQN_OFFLINE_DEMO') == '1':
        return []
    models = _models()
    return [name for name, configured in (
        ('gemini', bool(os.getenv('GEMINI_API_KEY'))),
        ('openai', bool(os.getenv('OPENAI_API_KEY'))),
        ('tokenhub', tokenhub_image_engine.is_available()),
    ) if configured and models[name]]


def _providers(hint=None):
    selected = hint or os.getenv('QJQN_IMAGE_PROVIDER', 'auto').strip().lower()
    return [name for name in _available() if selected == 'auto' or selected == name]


def image_gen_status():
    providers = _providers()
    name = providers[0] if providers else None
    return {'imageProvider': name, 'imageModel': _models().get(name), 'imageEditConfigured': bool(name)}


def _mime(data):
    if data.startswith(b'\x89PNG'):
        return 'image/png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image/webp'
    return 'image/jpeg'


def _gemini(prompt, images, model, post):
    key = os.environ['GEMINI_API_KEY']
    base = os.getenv('GOOGLE_GEMINI_IMAGE_BASE_URL') or os.getenv(
        'GOOGLE_GEMINI_BASE_URL', 'https://generativelanguage.googleapis.com')
    parts = [{'text': prompt}, *({'inlineData': {'mimeType': _mime(data), 'data': base64.b64encode(data).decode()}}
                                 for data in images)]
    url = f"{base.rstrip('/')}/v1beta/models/{model}:generateContent"
    headers = {'x-goog-api-key': key}
    body = {'contents': [{'role': 'user', 'parts': parts}], 'generationConfig': {'responseModalities': ['TEXT', 'IMAGE']}}
    try:
        response = post(url, body, headers, key, timeout=110)
    except ProviderHTTPError as exc:
        if exc.status_code not in {400, 422} or not any(word in str(exc).lower() for word in ('modalit', '模态')):
            raise
        response = post(url, {**body, 'generationConfig': {'responseModalities': ['IMAGE']}}, headers, key, timeout=110)
    for candidate in response.get('candidates', ()):
        for part in candidate.get('content', {}).get('parts', ()):
            data = part.get('inlineData') or part.get('inline_data')
            if data and not part.get('thought'):
                return base64.b64decode(data['data'], validate=True), None
    raise ProviderError('Gemini 未返回参考图')


def _openai(prompt, images, model, size):
    base = os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
    files = [('image[]', (f'reference-{i}.{_mime(data).split("/")[1]}', data, _mime(data)))
             for i, data in enumerate(images)]
    with httpx.Client(timeout=180, follow_redirects=False) as client:
        response = client.post(f'{base}/images/edits', files=files,
                               data={'model': model, 'prompt': prompt, 'size': size},
                               headers={'Authorization': f"Bearer {os.environ['OPENAI_API_KEY']}"})
        response.raise_for_status()
        output = response.json()['data'][0]
        if encoded := output.get('b64_json'):
            return base64.b64decode(encoded, validate=True), None
        return download_asset(client, output.get('url'), ('oaidalleapiprodscus.blob.core.windows.net',
                                                            'openai.com', 'oaiusercontent.com'), 12), None


def generate_view(prompt, reference_images, *, provider=None, size='1024x1024', prefer_hosted=False, _post=None):
    if not reference_images:
        raise ValueError('至少需要一张参考图')
    providers = _providers(provider)
    if not providers:
        raise ProviderNotConfigured('图像生成服务尚未配置')
    if prefer_hosted and 'tokenhub' in providers:
        providers = ['tokenhub', *(name for name in providers if name != 'tokenhub')]
    models = _models()
    failure = None
    for name in providers:
        model = models[name]
        try:
            if name == 'gemini':
                data, url = _gemini(prompt, reference_images, model, _post or post_json)
            elif name == 'openai':
                data, url = _openai(prompt, reference_images, model, size)
            else:
                data, url = tokenhub_image_engine.edit(prompt, reference_images)
            with Image.open(io.BytesIO(data)) as image:
                if image.width * image.height > 25_000_000:
                    raise ValueError('参考图像素过大')
                image.verify()
            return GeneratedImage(data, url, name, model)
        except ProviderError as exc:
            failure = exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, OSError) as exc:
            failure = request_error(name, exc)
    raise failure from None
