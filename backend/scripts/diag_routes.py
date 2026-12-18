"""Diagnose the FastAPI route structure on this machine's FastAPI version."""
import fastapi
from fastapi.routing import APIRoute

from app.main import app

print(f"FastAPI version: {fastapi.__version__}")
print(f"app.routes length: {len(app.routes)}")
print()

for i, route in enumerate(app.routes):
    cls = type(route).__name__
    attrs = [a for a in dir(route) if not a.startswith("_")]
    interesting = [a for a in attrs if a in (
        "path", "routes", "router", "app", "endpoint", "methods",
        "prefix", "path_format", "path_regex",
    )]
    print(f"[{i}] {cls}")
    print(f"    interesting attrs: {interesting}")
    for a in interesting:
        try:
            v = getattr(route, a)
            if callable(v):
                print(f"    {a}: <callable>")
            elif hasattr(v, "__iter__") and not isinstance(v, str):
                try:
                    print(f"    {a}: <iterable len={len(v)}>")
                except TypeError:
                    print(f"    {a}: {v!r}")
            else:
                print(f"    {a}: {v!r}")
        except Exception as e:
            print(f"    {a}: ERROR {e}")
    print()
