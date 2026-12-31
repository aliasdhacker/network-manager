import pytest

from services.dns_parser import parse_bind_zone


def test_a_records_in_any_case_and_field_order():
    zone = (
        'alpha    in  a  192.0.2.10\n'
        'bravo    IN 3600 A 192.0.2.11\n'
        'charlie  3600 in a 192.0.2.12\n'
        'delta    a 192.0.2.13\n'
        'echo     in aaaa 2001:db8::1\n'
    )
    hosts = parse_bind_zone(zone)['hosts']
    assert [(h['name'], h['ip']) for h in hosts] == [
        ('alpha', '192.0.2.10'), ('bravo', '192.0.2.11'),
        ('charlie', '192.0.2.12'), ('delta', '192.0.2.13'),
    ]


def test_ptr_records_in_any_case_and_field_order():
    zone = (
        '10  in  ptr  alpha.example.test.\n'
        '11  IN 3600 PTR bravo.example.test.\n'
    )
    hosts = parse_bind_zone(zone, 'reverse')['hosts']
    assert [(h['ip_last_octet'], h['hostname']) for h in hosts] == [
        ('10', 'alpha.example.test'), ('11', 'bravo.example.test'),
    ]


@pytest.mark.parametrize('fields', [
    '1h', '1H IN', 'IN 1d', '1w2d', '1h30m IN', '90s', '45M',
])
def test_a_record_ttl_may_use_units(fields):
    zone = (f'alpha {fields} A 192.0.2.10\n'
            f'      {fields} A 192.0.2.11\n')
    hosts = parse_bind_zone(zone)['hosts']
    assert [(h['name'], h['ip']) for h in hosts] == [
        ('alpha', '192.0.2.10'), ('alpha', '192.0.2.11'),
    ]


def test_ptr_record_ttl_may_use_units():
    hosts = parse_bind_zone('10 1d IN PTR alpha.example.test.\n', 'reverse')['hosts']
    assert [(h['ip_last_octet'], h['hostname']) for h in hosts] == [
        ('10', 'alpha.example.test'),
    ]
