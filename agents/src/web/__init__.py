from draive import load_env

load_env()  # before anything reads the environment

from web.application import app

__all__ = [
    "app",
]
