"""Download the models LitFlow needs, once. No document leaves the machine in this step.

    python -m backend.setup_models              everything the local edition uses
    python -m backend.setup_models --text-only  built-in MiniLM only, for hosting and for the tests
"""
import asyncio
import sys

from backend.config import settings
from backend.services import image_encoder, llm_client, text_encoder


async def pull(models: list[str]) -> None:
    """Ask Ollama for the models it does not have yet."""
    async with llm_client.connection():
        present = await llm_client.all_tags()
        for model in models:
            if model in present or f'{model}:latest' in present:
                continue
            async for event in llm_client.install(model):
                if 'error' in event:
                    raise SystemExit('\n' + event['error'])
                print(f"\r  {model}: {event.get('progress', 100)}%  ", end='', flush=True)
            print()


def main() -> None:
    if '--text-only' in sys.argv:
        print('Text search (MiniLM, about 90 MB)', flush=True)
        text_encoder.install()
        return
    if text_encoder.active() == text_encoder.MINILM:
        text_encoder.install()
    if not image_encoder.ready():
        print('  Image search (SigLIP, about 200 MB)', flush=True)
        image_encoder.install()
    if llm_client.ollama:
        wanted = [settings.local_llm_model]
        if text_encoder.active() != text_encoder.MINILM:
            wanted.append(settings.text_model)
        asyncio.run(pull(wanted))


if __name__ == '__main__':
    main()
