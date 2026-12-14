"""Authenticated HTTPS CONNECT gateway for CheezyT MCP outbound traffic.

Run only on a host that exposes raw TCP/TLS on port 443. Do not put this behind
an ordinary HTTP reverse proxy: CONNECT tunnels must reach this process intact.
"""
import asyncio
import base64
import hmac
import ipaddress
import os
import socket
import ssl
from urllib.parse import unquote

MAX_HEADER_BYTES = 8192
MAX_CONNECTIONS = 100

def resolve_public_target(host: str, port: int, resolver=socket.getaddrinfo):
    if port != 443:
        raise ValueError("Only TCP port 443 is allowed")
    host = unquote(host).rstrip(".").lower()
    if not host or any(ch in host for ch in "/\\?#@"):
        raise ValueError("Invalid destination hostname")
    blocked = (".localhost", ".local", ".internal", ".home.arpa", ".test", ".invalid", ".example")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(blocked):
        raise ValueError("Local destination names are blocked")
    try:
        literal = ipaddress.ip_address(host)
        addresses = [(literal, socket.AF_INET6 if literal.version == 6 else socket.AF_INET)]
    except ValueError:
        try:
            records = resolver(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError("Destination DNS lookup failed") from exc
        addresses = []
        for family, _socktype, _proto, _canonname, sockaddr in records:
            try:
                address = ipaddress.ip_address(sockaddr[0])
            except ValueError:
                raise ValueError("DNS returned an invalid address")
            addresses.append((address, family))
    if not addresses or any(not address.is_global for address, _family in addresses):
        raise ValueError("Destination must resolve only to public IP addresses")
    # Return the already-resolved IP. The outbound socket connects to this literal
    # address, never performing a second DNS lookup (DNS-rebinding protection).
    return addresses[0]

def parse_authority(authority: str):
    if authority.startswith("["):
        end = authority.find("]")
        if end < 0 or authority[end + 1:end + 2] != ":":
            raise ValueError("Invalid CONNECT authority")
        host, port_text = authority[1:end], authority[end + 2:]
    else:
        if authority.count(":") != 1:
            raise ValueError("CONNECT must include a hostname and port")
        host, port_text = authority.rsplit(":", 1)
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ValueError("Invalid destination port") from exc
    return host, port

def authorized(headers, token):
    value = headers.get("proxy-authorization", "")
    if not value.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(value[6:], validate=True).decode("utf-8")
    except Exception:
        return False
    username, separator, password = decoded.partition(":")
    return bool(separator and username == "cheezyt" and hmac.compare_digest(password, token))

async def send_error(writer, status, message):
    body = (message + "\n").encode()
    writer.write(f"HTTP/1.1 {status}\r\nConnection: close\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
    try:
        await writer.drain()
    except Exception:
        pass
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:
        pass

async def pipe(reader, writer):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

async def handle_client(reader, writer, token):
    upstream_writer = None
    try:
        first = await asyncio.wait_for(reader.readline(), timeout=10)
        if len(first) > 2048:
            await send_error(writer, "400 Bad Request", "Request line too long")
            return
        parts = first.decode("ascii", "strict").strip().split()
        if len(parts) != 3 or parts[0].upper() != "CONNECT" or parts[2] not in ("HTTP/1.0", "HTTP/1.1"):
            await send_error(writer, "405 Method Not Allowed", "Only HTTPS CONNECT is supported")
            return
        headers = {}
        total = len(first)
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=10)
            total += len(line)
            if total > MAX_HEADER_BYTES:
                await send_error(writer, "431 Request Header Fields Too Large", "Headers too large")
                return
            if line in (b"\r\n", b"\n", b""):
                break
            try:
                name, value = line.decode("ascii", "strict").split(":", 1)
            except ValueError:
                await send_error(writer, "400 Bad Request", "Malformed header")
                return
            name = name.strip().lower()
            if name in headers:
                await send_error(writer, "400 Bad Request", "Duplicate headers are not accepted")
                return
            headers[name] = value.strip()
        if not authorized(headers, token):
            await send_error(writer, "407 Proxy Authentication Required", "Gateway authentication required")
            return
        try:
            host, port = parse_authority(parts[1])
            address, family = await asyncio.wait_for(asyncio.to_thread(resolve_public_target, host, port), timeout=8)
        except (ValueError, asyncio.TimeoutError):
            await send_error(writer, "403 Forbidden", "Destination is not allowed")
            return
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(str(address), port=port, family=family), timeout=10
            )
        except (OSError, asyncio.TimeoutError):
            await send_error(writer, "502 Bad Gateway", "Could not connect to approved destination")
            return
        writer.write(b"HTTP/1.1 200 Connection Established\r\nProxy-Agent: CheezyT-Egress-Gateway\r\n\r\n")
        await writer.drain()
        down = asyncio.create_task(pipe(reader, upstream_writer))
        up = asyncio.create_task(pipe(upstream_reader, writer))
        done, pending = await asyncio.wait((down, up), return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await asyncio.gather(*done, return_exceptions=True)
    except (asyncio.TimeoutError, UnicodeError, ConnectionError):
        if not writer.is_closing():
            await send_error(writer, "400 Bad Request", "Invalid or timed-out proxy request")
    finally:
        if upstream_writer and not upstream_writer.is_closing():
            upstream_writer.close()
            try:
                await upstream_writer.wait_closed()
            except Exception:
                pass
        if not writer.is_closing():
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

async def main():
    token = os.getenv("MCP_EGRESS_PROXY_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("MCP_EGRESS_PROXY_TOKEN must be at least 32 characters")
    cert = os.getenv("MCP_GATEWAY_TLS_CERT", "/run/secrets/gateway.crt")
    key = os.getenv("MCP_GATEWAY_TLS_KEY", "/run/secrets/gateway.key")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    server = await asyncio.start_server(
        lambda reader, writer: handle_client(reader, writer, token),
        host="0.0.0.0", port=int(os.getenv("PORT", "443")),
        ssl=context, limit=MAX_HEADER_BYTES
    )
    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    asyncio.run(main())
