import re
import zlib

import pytest

from app import create_app
from config import Config


@pytest.fixture
def client(tmp_path):
    class TestConfig(Config):
        DATABASE_PATH = str(tmp_path / 'test.db')

    return create_app(TestConfig).test_client()


def _pdf_text(data):
    streams = re.findall(rb'stream\r?\n(.*?)\r?\nendstream', data, re.DOTALL)
    return b''.join(zlib.decompress(s) for s in streams).decode('latin-1')


def test_pdf_report_accepts_curly_quotes_and_dashes(client):
    page = client.get('/subnets/new').get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
    form = {'cidr': '192.0.2.0/24', 'name': 'Lab \u2013 Bench',
            'description': 'The \u201cspare\u201d rack\u2019s subnet\u2026',
            'csrf_token': token}
    client.post('/subnets/', data=form)

    response = client.get('/subnets/1/pdf')

    assert response.status_code == 200
    text = _pdf_text(response.data)
    assert 'Lab - Bench' in text
    assert 'The "spare" rack\'s subnet...' in text
    # WSGI servers send headers as latin-1
    disposition = response.headers['Content-Disposition']
    disposition.encode('latin-1')
    assert "filename*=UTF-8''Lab_%E2%80%93_Bench_192.0.2.0-24.pdf" in disposition
