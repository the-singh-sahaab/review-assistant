"""One-time download of the search models. No document leaves the machine in this step.

    python -m backend.setup_models              text and image search
    python -m backend.setup_models --text-only  smaller install without image search
"""
import sys

from backend.services import image_encoder, text_encoder


def main() -> None:
    print('Text search (MiniLM, ~90 MB)…', flush=True)
    text_encoder.install()
    if '--text-only' not in sys.argv:
        print('Image search (SigLIP, ~215 MB)…', flush=True)
        image_encoder.install()
    print('Search models are ready.')


if __name__ == '__main__':
    main()
