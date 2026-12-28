# Serve the page over HTTPS

Finish private password setup first. Restrict the backend port to the proxy. These examples assume the proxy and hemoscout share a private Docker network and the proxy handles certificates. Replace `scout.example.org` with your DNS name.

Set these keys inside the existing `[server]` section, then restart. Preserve Host, including any nonstandard port. Don’t rewrite Origin.

```ini
allow_hosts = scout.example.org
secure_cookie = yes
```

For `https://media.example.org/hemoscout/`, use `allow_hosts = media.example.org` and `url_base = /hemoscout`. Forward the entire path, without stripping the prefix. Use the trailing slash in bookmarks. Keep the unprefixed `/health` available to local probes.

## Caddy

This Caddyfile uses a dedicated name and removes incoming identity headers:

```caddyfile
scout.example.org {
    reverse_proxy hemoscout:8877 {
        header_up -Remote-User
        header_up -X-Authentik-Username
    }
}
```

## Traefik

With the Docker provider and an existing `websecure` entry point, add these service labels. Configure a certificate or resolver in Traefik. Leave proxy sign-in off unless an authentication middleware protects all routes.

```yaml
labels:
  traefik.enable: "true"
  traefik.http.routers.scout.rule: Host(`scout.example.org`)
  traefik.http.routers.scout.entrypoints: websecure
  traefik.http.routers.scout.tls: "true"
  traefik.http.services.scout.loadbalancer.server.port: "8877"
```

## nginx

Inside an HTTPS server block for the chosen name, pass the original host and replace forwarded addresses with the actual client address:

```nginx
location / {
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header Remote-User "";
    proxy_set_header X-Authentik-Username "";
    proxy_pass http://hemoscout:8877;
}
```

## Sign in through Authelia or Authentik

**An accepted identity has full access.** Configure your proxy to reject unauthenticated requests and restrict access to administrators. Remove any incoming identity header. Set it only from a successful authentication response. For example, after configuring nginx `auth_request` with Authelia, replace the empty `Remote-User` line above with:

```nginx
auth_request_set $verified_user $upstream_http_remote_user;
proxy_set_header Remote-User $verified_user;
```

Set the corresponding keys under `[server]`. Replace the documentation address with the proxy’s actual, fixed TCP peer address:

```ini
proxy_header = Remote-User
trusted_proxies = 192.0.2.10
```

For Authentik, use `X-Authentik-Username` for both `proxy_header` and the forwarded header, with `$upstream_http_x_authentik_username` as the source. Don’t trust a shared Docker subnet or a gateway that also forwards direct clients. Forwarded addresses aren’t proof of identity. Test in a signed-out browser: the proxy must require authentication even if a client supplies its own identity header.
