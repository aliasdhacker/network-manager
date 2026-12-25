import io
import re

import pytest

from app import create_app
from config import Config
from services.dhcp_parser import parse_dnsmasq_config
from services.import_export import parse_csv


@pytest.fixture
def client(tmp_path):
    class TestConfig(Config):
        DATABASE_PATH = str(tmp_path / 'test.db')

    return create_app(TestConfig).test_client()


def _preview(client, format_type, data):
    page = client.get('/integration/import').get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
    form = {'format': format_type, 'csrf_token': token,
            'file': (io.BytesIO(data), 'upload.txt')}
    return client.post('/integration/import', data=form,
                       follow_redirects=True).get_data(as_text=True)


def test_csv_short_row_is_imported():
    hosts = parse_csv('ip_address,mac_address,hostname,notes,tags\n'
                      '192.0.2.10\n')['hosts']
    assert [h['ip'] for h in hosts] == ['192.0.2.10']
    assert hosts[0]['hostname'] == ''
    assert hosts[0]['tags'] == []
    assert hosts[0]['assignment_type'] == 'static'
    assert hosts[0]['device_type'] == 'unknown'


def test_csv_with_semicolons_is_imported():
    hosts = parse_csv('ip_address;hostname;tags\r\n'
                      '192.0.2.10;printer;lab,office\r\n')['hosts']
    assert [(h['ip'], h['hostname']) for h in hosts] == [('192.0.2.10', 'printer')]
    assert hosts[0]['tags'] == ['lab', 'office']


def test_csv_with_commas_keeps_semicolons_in_values():
    hosts = parse_csv('ip_address,notes\n192.0.2.10,rack 1; shelf 2\n')['hosts']
    assert hosts[0]['notes'] == 'rack 1; shelf 2'


@pytest.mark.parametrize('line', [
    'dhcp-host=00:00:5E:00:53:01,192.0.2.10,',
    'dhcp-host=00:00:5E:00:53:01,192.0.2.10,,12h',
])
def test_dnsmasq_empty_field_is_accepted(line):
    hosts = parse_dnsmasq_config(line)['hosts']
    assert [h['ip'] for h in hosts] == ['192.0.2.10']
    assert hosts[0]['name'] == 'device-192.0.2.10'


@pytest.mark.parametrize('format_type, text', [
    ('csv', 'ip_address,hostname\r\n192.0.2.10,printer\r\n'),
    ('dnsmasq', 'dhcp-host=00:00:5E:00:53:01,192.0.2.10,printer\r\n'),
])
def test_upload_with_a_byte_order_mark(client, format_type, text):
    page = _preview(client, format_type, text.encode('utf-8-sig'))
    assert 'Import 1 Entries' in page
