# CheezyT MCP egress gateway

This is a standalone authenticated HTTPS CONNECT proxy for MCP outbound traffic.

## Required hosting capability

The host must expose raw TCP/TLS on public port 443 and pass CONNECT traffic through to this process. An ordinary HTTP-only web service or reverse proxy is not suitable. The gateway has not been deployed or externally penetration-tested; keep MCP disabled until that happens.

## Configure

- `MCP_EGRESS_PROXY_TOKEN`: same random secret (at least 32 characters) on the gateway and CheezyT app.
- `MCP_GATEWAY_TLS_CERT`: path to the gateway's TLS certificate chain.
- `MCP_GATEWAY_TLS_KEY`: path to the matching private key.
- `PORT`: defaults to 443.

Run `python -m gateway.proxy`. The certificate must be valid for the public gateway hostname. Do not commit the token or private key.

In CheezyT's private environment set:
- `MCP_EGRESS_PROXY=https://your-gateway-hostname`
- `MCP_EGRESS_PROXY_TOKEN=<the same random secret>`

Only after the gateway is deployed and tested should an administrator set `MCP_EGRESS_GUARD=true` and `MCP_ENABLED=true`.

## Enforced policy

- Only HTTP CONNECT requests to TCP port 443 are accepted.
- Proxy Basic authentication is required and compared in constant time.
- DNS is resolved once at the gateway; every returned address must be globally routable.
- The upstream socket connects to the already-resolved IP literal, preventing a second DNS lookup and DNS rebinding.
- Local names, private, loopback, link-local, reserved, multicast and metadata addresses are rejected.
- The proxy does not decrypt the MCP server's TLS connection.
- The MCP client separately disables ambient proxy settings and redirects outside the MCP endpoint's origin.

The gateway is deliberately small. Before enabling it for real users, add host-level firewall rules, connection/rate limits, monitoring, automated certificate renewal, and independent security review.
