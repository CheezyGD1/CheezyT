import ipaddress
import socket
import pytest

from gateway.proxy import parse_authority, resolve_public_target

def test_gateway_only_allows_port_443():
    with pytest.raises(ValueError):
        resolve_public_target("example.com", 8443)

def test_gateway_rejects_private_dns_answers():
    def resolver(host, port, type):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", port))]
    with pytest.raises(ValueError, match="public"):
        resolve_public_target("example.com", 443, resolver)

def test_gateway_pins_public_dns_answer():
    def resolver(host, port, type):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port))]
    address, family = resolve_public_target("example.com", 443, resolver)
    assert str(address) == "8.8.8.8"
    assert family == socket.AF_INET

def test_gateway_rejects_local_hostnames():
    with pytest.raises(ValueError):
        resolve_public_target("metadata.google.internal", 443)

@pytest.mark.parametrize("value", ["example.com:443", "[2606:4700:4700::1111]:443"])
def test_parse_connect_authority(value):
    host, port = parse_authority(value)
    assert host
    assert port == 443

def test_parse_connect_rejects_bad_authority():
    with pytest.raises(ValueError):
        parse_authority("example.com")
