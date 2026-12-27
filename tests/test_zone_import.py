import pytest

from services.dns_parser import parse_bind_zone

ZONE = '''\
$TTL 86400
@       IN      SOA     ns1.example.test. admin.example.test. (
                        2026010101      ; Serial
                        3600 )          ; Refresh
@       IN      NS      ns1.example.test.
        IN      NS      ns2.example.test.
example.test.   3600    IN      NS      ns1.example.test.
NS      IN      NS      ns1.example.test.
'''


@pytest.mark.parametrize('line, name', [
    ('DNS1     IN  A  192.0.2.10', 'DNS1'),
    ('NS1      IN  A  192.0.2.10', 'NS1'),
    ('SENSOR   IN  A  192.0.2.10', 'SENSOR'),
    ('SOAK     IN  A  192.0.2.10', 'SOAK'),
    ('printer  IN  A  192.0.2.10  ; next to the DNS box', 'printer'),
])
def test_a_records_containing_ns_or_soa_are_imported(line, name):
    hosts = parse_bind_zone(ZONE + line + '\n')['hosts']
    assert hosts == [{'name': name, 'hostname': name, 'ip': '192.0.2.10'}]


def test_ptr_records_pointing_at_ns_names_are_parsed():
    content = ZONE + '10  IN  PTR  NS1.example.test.\n'
    hosts = parse_bind_zone(content, zone_type='reverse')['hosts']
    assert [h['hostname'] for h in hosts] == ['NS1.example.test']


@pytest.mark.parametrize('zone_type', ['forward', 'reverse'])
def test_soa_and_ns_records_are_not_imported(zone_type):
    assert parse_bind_zone(ZONE, zone_type=zone_type)['hosts'] == []
