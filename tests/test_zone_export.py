import pytest

from services.dns_parser import generate_bind_forward_zone, generate_bind_reverse_zone


def row(hostname):
    return {'ip_address': '192.0.2.10', 'dns_hostname': hostname}


def records(zone, record_type):
    return [line.split()[::3] for line in zone.splitlines()
            if line.split()[1:3] == ['IN', record_type]]


@pytest.mark.parametrize('hostname, written', [
    ('@', '@'),
    ('example.test', '@'),
    ('Example.TEST', '@'),
    ('alpha.Example.TEST', 'alpha'),
    ('alpha.example.test', 'alpha'),
    ('alpha', 'alpha'),
])
def test_forward_zone_does_not_repeat_the_domain(hostname, written):
    zone = generate_bind_forward_zone('example.test', [row(hostname)])
    assert records(zone, 'A') == [[written, '192.0.2.10']]


def test_reverse_zone_points_at_the_domain_for_the_at_sign():
    zone = generate_bind_reverse_zone(
        {'cidr': '192.0.2.0/24'}, [row('@')], 'example.test')
    assert records(zone, 'PTR') == [['10', 'example.test.']]
