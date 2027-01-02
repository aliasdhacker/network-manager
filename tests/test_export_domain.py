import re

import pytest

from app import create_app
from config import Config


@pytest.fixture
def client(tmp_path):
    class TestConfig(Config):
        DATABASE_PATH = str(tmp_path / 'test.db')

    return create_app(TestConfig).test_client()


@pytest.mark.parametrize('typed', ['example.test.', ''])
@pytest.mark.parametrize('format_type, filename', [
    ('bind_forward', 'db.example.test'),
    ('bind_reverse', 'db.reverse'),
])
def test_export_domain_gets_one_final_dot(client, format_type, filename, typed):
    token = re.search(r'name="csrf-token" content="([^"]+)"',
                      client.get('/subnets/new').get_data(as_text=True)).group(1)
    form = {'cidr': '192.0.2.0/24', 'name': 'Example', 'csrf_token': token}
    assert client.post('/subnets/', data=form).status_code == 302

    response = client.get(f'/integration/export/{format_type}?domain={typed}')

    zone = response.get_data(as_text=True)
    assert 'ns1.example.test. admin.example.test. (' in zone
    assert '..' not in zone
    assert response.headers['Content-Disposition'] == f'attachment; filename={filename}'
