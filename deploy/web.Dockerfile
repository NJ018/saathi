# The JoySide AI web front: the production React build served by Caddy, which also terminates HTTPS and forwards
# /api to the backend (docs/DEPLOYMENT.md#images). Build from the repository root:
#
#   docker build -f deploy/web.Dockerfile -t saathi-web .

ARG NODE_IMAGE=node:24.24.0-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6
ARG CADDY_IMAGE=caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

FROM ${NODE_IMAGE} AS build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund --ignore-scripts
COPY frontend/ ./
# Same-origin API behind Caddy, and the deferred Voice Lounge kept off.
ENV VITE_API_URL=/api \
    VITE_VOICE_LOUNGE_ENABLED=false
# The bundle must hold no credential: a Groq key, a Supabase secret key or a service-role token fails the build.
RUN npm run build \
 && if grep -rEl 'gsk_[A-Za-z0-9]{20}|sb_secret_|service_role|SUPABASE_SECRET' dist; then \
      echo "A credential-like string is in the frontend build" >&2; exit 1; fi

FROM ${CADDY_IMAGE}
# Caddy runs unprivileged; Compose lets it bind 80 and 443 through the container's own
# net.ipv4.ip_unprivileged_port_start, so no capability is needed. /data keeps certificates.
RUN addgroup -S -g 10002 caddy-web \
 && adduser -S -D -H -u 10002 -G caddy-web -s /sbin/nologin caddy-web \
 && mkdir -p /data/caddy /config/caddy \
 && chown -R caddy-web:caddy-web /data /config
COPY deploy/caddy/ /etc/caddy/
COPY --from=build /build/frontend/dist /srv
USER caddy-web:caddy-web
EXPOSE 80 443 443/udp
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:2019/config/"]
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
