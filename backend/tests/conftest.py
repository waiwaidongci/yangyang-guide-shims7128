import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_tmp = tempfile.mkdtemp(prefix='shims-test-')
os.environ['DATABASE_URL'] = f'sqlite:///{_tmp}/test.db'
os.environ['SEED_DEMO'] = 'false'
os.environ['JWT_SECRET'] = 'test-secret'
os.environ['ARTIFACT_DIR'] = _tmp

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from migrations.bootstrap import bootstrap  # noqa: E402
from scripts.seed_demo import seed  # noqa: E402
from src.main import app  # noqa: E402
from src.services.execution import claim, execute  # noqa: E402

PASSWORD = 'Demo-2611!'


@pytest.fixture(scope='session')
def client():
    bootstrap()
    seed()
    return TestClient(app)


@pytest.fixture(scope='session')
def tokens(client):
    result = {}
    for role in ('analyst', 'admin', 'viewer'):
        response = client.post('/api/auth/login', json={'email': f'{role}@demo.local', 'password': PASSWORD})
        assert response.status_code == 200, response.text
        result[role] = {'Authorization': f"Bearer {response.json()['access_token']}"}
    return result


def drain_queue():
    while True:
        job = claim()
        if job is None:
            return
        execute(job)
