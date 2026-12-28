import csv
import io
import re

import pytest

from app import create_app
from config import Config

HEADER = ('ip_address,mac_address,hostname,dns_name,subnet_cidr,'
          'assignment_type,device_type,location,notes,tags\n')
ROWS = (
    '192.0.2.10,00:00:5E:00:53:01,alpha,alpha.example.test,192.0.2.0/24,'
    'static,server,Rack 1,First note,"lab,core"\n'
    '192.0.2.11,,bravo,bravo.example.test,192.0.2.0/24,'
    'static,printer,Room 2,Second note,lab\n'
)


def _client(path):
    class TestConfig(Config):
        DATABASE_PATH = str(path)

    return create_app(TestConfig).test_client()


def _import(client, content):
    page = client.get('/subnets/new').get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
    response = client.post('/integration/import/execute', data={
        'csrf_token': token, 'format': 'csv', 'raw_content': content})
    assert response.status_code == 302


def _export(client):
    return client.get('/integration/export/csv').get_data(as_text=True)


def _fields(content):
    return {
        row['hostname']: (row['location'], row['notes'],
                          sorted(filter(None, (row.get('tags') or '').split(','))))
        for row in csv.DictReader(io.StringIO(content))
    }


EXPECTED = {
    'alpha': ('Rack 1', 'First note', ['core', 'lab']),
    'bravo': ('Room 2', 'Second note', ['lab']),
}


def test_csv_export_keeps_location_notes_and_tags(tmp_path):
    first = _client(tmp_path / 'first.db')
    _import(first, HEADER + ROWS)
    exported = _export(first)
    assert _fields(exported) == EXPECTED

    # and they survive a restore into an empty database
    second = _client(tmp_path / 'second.db')
    _import(second, exported)
    assert _fields(_export(second)) == EXPECTED
