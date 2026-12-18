"""List all API routes via the OpenAPI schema (works in FastAPI 0.168+)."""
import fastapi
from app.main import app

print(f"FastAPI version: {fastapi.__version__}")

schema = app.openapi()
paths = schema.get("paths", {})

print(f"Total paths in OpenAPI schema: {len(paths)}")
print(f"Total operations (method+path combos): {sum(len(v) for v in paths.values())}")
print("-" * 60)

for path in sorted(paths):
    methods = sorted(m.upper() for m in paths[path].keys())
    for method in methods:
        print(f"{method:8s} {path}")
