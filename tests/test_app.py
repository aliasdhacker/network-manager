import re

import pytest

from app import create_app
from config import Config


@pytest.fixture
def client(tmp_path):
    class TestConfig(Config):
        DATABASE_PATH = str(tmp_path / 'test.db')

    return create_app(TestConfig).test_client()


def _token(client):
    page = client.get('/subnets/new').get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)


@pytest.mark.parametrize('url', [
    '/', '/subnets/', '/subnets/new', '/devices/', '/devices/new',
    '/scanner/', '/integration/', '/integration/import',
])
def test_pages_load_with_an_empty_database(client, url):
    assert client.get(url).status_code == 200


def test_posts_without_a_token_are_rejected(client):
    form = {'cidr': '192.0.2.0/24', 'name': 'Example'}
    assert client.post('/subnets/', data=form).status_code == 400
    assert client.post('/scanner/api/start', json={}).status_code == 400


def test_posts_with_a_token_are_accepted(client):
    token = _token(client)
    form = {'cidr': '192.0.2.0/24', 'name': 'Example', 'csrf_token': token}
    assert client.post('/subnets/', data=form).status_code == 302

    response = client.post('/subnets/1/quick-assign',
                           json={'ip_address': '192.0.2.10'},
                           headers={'X-CSRFToken': token})
    assert response.status_code == 200


@pytest.mark.parametrize('host, status', [
    ('localhost:5000', 200), ('127.0.0.1:5000', 200), ('[::1]:5000', 200),
    ('192.0.2.10', 200), ('rebind.example.test', 400),
    ('localhost.example.test', 400),
])
def test_host_header_is_checked(client, host, status):
    assert client.get('/', headers={'Host': host}).status_code == status


def test_listed_host_names_are_accepted(tmp_path):
    class NamedConfig(Config):
        DATABASE_PATH = str(tmp_path / 'named.db')
        ALLOWED_HOSTS = 'netmanager.example.test'

    client = create_app(NamedConfig).test_client()
    headers = {'Host': 'netmanager.example.test:5000'}
    assert client.get('/', headers=headers).status_code == 200


def test_device_names_are_escaped_in_the_ip_map(client):
    token = _token(client)
    form = {'cidr': '192.0.2.0/24', 'name': 'Example', 'csrf_token': token}
    client.post('/subnets/', data=form)
    client.post('/subnets/1/quick-assign',
                json={'ip_address': '192.0.2.10', 'hostname': '<img src=x>'},
                headers={'X-CSRFToken': token})

    page = client.get('/subnets/1').get_data(as_text=True)
    assert '<img src=x>' not in page
    # Bootstrap renders popover text as HTML, so it must stay escaped there
    assert 'Device: &amp;lt;img src=x&amp;gt;' in page
