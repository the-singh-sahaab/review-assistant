import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, AsyncOpenAI
from sqlmodel import Session

from backend.config import settings
from backend.db.models import ModelPreference
from backend.services import browser_model
from backend.services.browser_model import ModelError


generation_lock = asyncio.Semaphore(1)


client: AsyncOpenAI
transport: httpx.AsyncClient


@asynccontextmanager
async def connection():
    # Keep one connection pool per application lifespan, without environment-configured proxies.
    global client, transport
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as transport:
        client = AsyncOpenAI(base_url=endpoint, api_key='local', max_retries=0,
                             timeout=settings.local_llm_timeout, http_client=transport)
        yield


server = settings.local_llm_base_url
if settings.container_ollama:
    server = 'http://ollama:11434/v1'
if settings.ollama_service_url:
    server = settings.ollama_service_url
# Windows tries IPv6 first for 'localhost', adding two seconds to every new connection.
# `server` keeps its configured spelling because saved model preferences are keyed by it.
endpoint = server.replace('//localhost', '//127.0.0.1')
ollama = bool(settings.ollama_service_url) or urlsplit(server).port == 11434
# Qwen3-VL reads text and figures with one set of weights, so nothing has to be swapped in and out
# of memory between questions. litflow.py picks the size that fits the graphics card.
downloads = {
    'qwen3-vl:4b-instruct': 'Qwen3-VL · 4B · text and figures, for 6 to 8 GB GPUs',
    'qwen3-vl:2b-instruct': 'Qwen3-VL · 2B · text and figures, smallest',
    'qwen3-vl:8b-instruct': 'Qwen3-VL · 8B · stronger, for GPUs with 10 GB or more',
    'qwen3-vl:30b-a3b-instruct': 'Qwen3-VL · 30B · strongest, for GPUs with 24 GB',
    'llama3.2:3b': 'Llama 3.2 · 3B · fastest text answers',
    'nemotron-3-nano:4b': 'NVIDIA Nemotron 3 Nano · 4B',
    settings.text_model: 'Search model · finds passages by meaning',
}
_cache: dict[str, tuple[float, object]] = {}
log = logging.getLogger(__name__)


def native(path: str) -> str:
    return endpoint.removesuffix('/v1') + path


def selected(db: Session) -> str:
    preference = db.get(ModelPreference, server)
    return preference.name if preference else settings.local_llm_model


async def _fetch(path: str, body: dict | None = None):
    response = await (transport.post(native(path), json=body, timeout=5) if body
                      else transport.get(native(path), timeout=5))
    response.raise_for_status()
    return response.json()


async def installed(fresh: bool = False) -> list[str]:
    """Chat models on this server. Cached briefly: every question checks this list."""
    known = _cache.get('installed')
    if known and not fresh and time.monotonic() - known[0] < 30:
        return known[1]
    if ollama:
        # Ollama's OpenAI endpoint also lists cloud aliases and embedders. Only keep local chat weights.
        names = [entry['name'] for entry in (await _fetch('/api/tags'))['models']
                 if not entry.get('remote_model') and not entry.get('remote_host')
                 and 'embed' not in entry['name']
                 and 'bert' not in (entry.get('details') or {}).get('family', '')]
    else:
        names = [item.id for item in (await client.with_options(timeout=5).models.list()).data]
    names = sorted({name for name in names if not name.lower().endswith((':cloud', '-cloud'))})
    _cache['installed'] = (time.monotonic(), names)
    return names


async def capabilities(model: str) -> set[str]:
    """What a model can do, e.g. {'completion', 'vision', 'thinking'}. Fixed per tag, so kept."""
    if not ollama:
        return set()
    if model not in _cache:
        try:
            _cache[model] = (0, set((await _fetch('/api/show', {'model': model})).get('capabilities') or []))
        except (httpx.HTTPError, ValueError, AttributeError):
            return set()
    return _cache[model][1]


async def vision_model(chat_model: str) -> str | None:
    """Prefer a model that is already loaded over a better one that would have to be swapped in."""
    try:
        names = await installed()
    except (APIError, httpx.HTTPError, ValueError, KeyError):
        return None
    for name in (settings.local_vision_model, chat_model, *names):
        if name in names and 'vision' in await capabilities(name):
            return name
    # Servers other than Ollama do not report capabilities: trust an explicit setting.
    return settings.local_vision_model or None if not ollama else None


async def preload(model: str) -> None:
    """Load weights before the first question instead of during it."""
    if not ollama or settings.pilot:
        return
    try:
        if model in await installed():
            await transport.post(native('/api/generate'), timeout=300,
                                 json={'model': model, 'keep_alive': settings.model_keep_alive})
    except (httpx.HTTPError, ValueError, KeyError):
        log.info('Could not preload %s; it will load with the first question.', model)


async def memory(model: str) -> dict:
    """Whether the model is resident, and how much of it fits on the GPU."""
    try:
        for entry in (await _fetch('/api/ps'))['models'] if ollama else []:
            if entry['name'] == model:
                return {'loaded': True, 'gpu': round(100 * entry.get('size_vram', 0) / max(1, entry['size']))}
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    return {'loaded': False, 'gpu': None}


async def status(model: str) -> dict:
    try:
        names = await installed(fresh=True)
        if model not in names and f'{model}:latest' in names:
            model += ':latest'
        state = 'connected' if model in names else 'missing'
    except (APIError, httpx.HTTPError, ValueError, AttributeError, KeyError, TypeError):
        names = []
        state = 'offline'
    if settings.pilot:
        names.append(browser_model.NAME)
        return {'model':model, 'models':names, 'state':'connected' if model in names else 'missing',
                'url':'Private pilot', 'downloads':{}, 'pilot':True}
    if state == 'offline':
        return {'model': model, 'models': [], 'state': state, 'url': server, 'downloads': {}}
    present = {*names, *(await all_tags() if ollama else [])}
    available = {key: title for key, title in downloads.items() if key and key not in present}
    seeing = [name for name in names if 'vision' in await capabilities(name)]
    return {'model': model, 'models': names, 'state': state, 'url': server, 'vision_models': seeing,
            'vision': await vision_model(model), 'downloads': available if ollama else {}, **await memory(model)}


async def all_tags() -> list[str]:
    try:
        return [entry['name'] for entry in (await _fetch('/api/tags'))['models']]
    except (httpx.HTTPError, ValueError, KeyError):
        return []


async def install(model: str) -> AsyncIterator[dict]:
    """Ask local Ollama to install an approved tag. No document data is included."""
    url = native('/api/pull')
    try:
        async with transport.stream('POST', url, json={'model': model, 'stream': True}, timeout=120) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                if data.get('error'):
                    break
                if data.get('status') == 'success':
                    _cache.clear()
                    yield {'done': True}
                    return
                if data.get('total'):
                    yield {'progress': round(data.get('completed', 0) * 100 / data['total'])}
    except (httpx.HTTPError, ValueError, TypeError):
        pass
    yield {'error': f'Download failed. Check your connection and free space, or run ollama pull {model}.'}


@asynccontextmanager
async def handle_errors(model: str):
    try:
        if ollama:
            names = await installed()
            if model not in names and f'{model}:latest' not in names:
                raise ModelError(f'{model} is not installed locally. Select another model in settings.')
        if settings.pilot:
            async with generation_lock:
                yield
        else:
            yield
    except APITimeoutError as exc:
        raise ModelError('Model timed out. Increase LOCAL_LLM_TIMEOUT or try a smaller model.') from exc
    except (APIConnectionError, httpx.ConnectError) as exc:
        raise ModelError('Local model server offline. Start Ollama or llama.cpp and retry.') from exc
    except APIStatusError as exc:
        raise ModelError(f'Local server returned {exc.status_code}. Check that {model} is loaded and has enough context.') from exc
    except (APIError, httpx.HTTPError, ValueError, AttributeError, IndexError, KeyError, TypeError) as exc:
        raise ModelError('Invalid or interrupted response from the local model server.') from exc


async def _tuning(model: str) -> dict:
    if not ollama:
        return {}
    extra = {'keep_alive': settings.model_keep_alive}
    if 'thinking' in await capabilities(model):
        # Hidden reasoning looks like a frozen chat, and the evidence is already in the prompt.
        extra['reasoning_effort'] = 'none'
    return {'extra_body': extra}


async def complete(system: str, prompt: str, *, model: str, response_schema: dict | None = None) -> str:
    options = {}
    if response_schema:
        options['response_format'] = {
            'type': 'json_schema',
            'json_schema': {'name': 'result', 'strict': True, 'schema': response_schema},
        }
    messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': prompt}]
    if settings.pilot and model == browser_model.NAME:
        return ''.join([part async for part in browser_model.generate(messages, response_schema)])
    async with handle_errors(model):
        tuning = await _tuning(model)
        try:
            result = await client.chat.completions.create(
                model=model, messages=messages, temperature=0.1, max_tokens=1200, **options, **tuning,
            )
        except APIStatusError as exc:
            # Older inference servers may only support plain JSON mode.
            if not response_schema or exc.status_code not in (400, 422):
                raise
            result = await client.chat.completions.create(
                model=model, messages=messages, temperature=0.1, max_tokens=1200,
                response_format={'type': 'json_object'}, **tuning,
            )
        text = result.choices[0].message.content
        if not text or not text.strip():
            raise ModelError('The local model returned an empty response.')
        return text.strip()


async def stream(messages: list[dict], *, model: str) -> AsyncIterator[str]:
    if settings.pilot and model == browser_model.NAME:
        async for part in browser_model.generate(messages):
            yield part
        return
    async with handle_errors(model):
        response = await client.chat.completions.create(model=model, messages=messages,
                                                        temperature=0.2, max_tokens=900, stream=True,
                                                        **await _tuning(model))
        async with response:
            async for chunk in response:
                if chunk.choices and (text := chunk.choices[0].delta.content):
                    yield text
