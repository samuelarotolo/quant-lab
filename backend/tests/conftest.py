"""Test bootstrap: satisfy required Settings fields before app imports."""

import os

_DUMMIES = {
    "APP_PASSWORD": "test",
    "SECRET_KEY": "test-secret",
    "ANTHROPIC_API_KEY": "test-key",
    "DATABASE_URL": "postgresql+asyncpg://test:test@localhost:5432/test",
    "S3_ENDPOINT": "http://localhost:9000",
    "S3_ACCESS_KEY": "test",
    "S3_SECRET_KEY": "test",
}

for key, value in _DUMMIES.items():
    os.environ.setdefault(key, value)
