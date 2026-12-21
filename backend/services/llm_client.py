import asyncio
import json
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
        client = AsyncOpenAI(base_url=server, api_key='local', max_retries=0,
                             timeout=settings.local_llm_timeout, http_client=transport)
        yield


server = settings.local_llm_base_url
if settings.container_ollama:
    server = 'http://ollama:11434/v1'
if settings.ollama_service_url:
    server = settings.ollama_service_url
ollama = bool(settings.ollama_service_url) or urlsplit(server).port == 11434
downloads = {
    'llama3.2:3b': 'Llama 3.2 · 3B',
    'deepseek-r1:1.5b': 'DeepSeek R1 · 1.5B',
    'qwen3:4b': 'Qwen 3 · 4B',
    'nemotron-3-nano:4b': 'NVIDIA Nemotron 3 Nano · 4B',
}


def selected(db: Session) -> str:
    preference = db.get(ModelPreference, server)
    return preference.name if preference else settings.local_llm_model


async def installed() -> list[str]:
    # Ollama's OpenAI compatibility endpoint also lists cloud aliases. Only allow local weights.
    if ollama:
        response = await transport.get(server.removesuffix('/v1') + '/api/tags', timeout=5)
        response.raise_for_status()
        names = [entry['name'] for entry in response.json()['models']
                 if not entry.get('remote_model') and not entry.get('remote_host')]
    else:
        models = await client.with_options(timeout=5).models.list()
        names = [item.id for item in models.data]
    return sorted({name for name in names if not name.lower().endswith((':cloud', '-cloud'))})


async def status(model: str) -> dict:
    try:
        names = await installed()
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
    available = {key: title for key, title in downloads.items() if key not in names}
    return {'model': model, 'models': names, 'state': state, 'url': server,
            'downloads': available if ollama and state != 'offline' else {}}


async def install(model: str) -> AsyncIterator[dict]:
    """Ask local Ollama to install an approved tag. No document data is included."""
    url = server.removesuffix('/v1') + '/api/pull'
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


async def complete(system: str, prompt: str, *, model: str, response_schema: dict | None = None) -> str:
    options = {}
    if response_schema:
        options['response_format'] = {
            'type': 'json_schema',
            'json_schema': {'name': 'comparison', 'strict': True, 'schema': response_schema},
        }
    messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': prompt}]
    if settings.pilot and model == browser_model.NAME:
        return ''.join([part async for part in browser_model.generate(messages, response_schema)])
    async with handle_errors(model):
        try:
            result = await client.chat.completions.create(
                model=model, messages=messages, temperature=0.1, max_tokens=1200, **options,
            )
        except APIStatusError as exc:
            # Older inference servers may only support plain JSON mode.
            if not response_schema or exc.status_code not in (400, 422):
                raise
            result = await client.chat.completions.create(
                model=model, messages=messages, temperature=0.1, max_tokens=1200,
                response_format={'type': 'json_object'},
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
                                                        temperature=0.2, max_tokens=1200, stream=True)
        async with response:
            async for chunk in response:
                if chunk.choices and (text := chunk.choices[0].delta.content):
                    yield text
