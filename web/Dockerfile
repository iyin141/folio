# Folio web. Build context = web/ (docker-compose `web` service: build: ./web). Builds for linux/arm64 or amd64.
#   docker buildx build --platform linux/arm64 -t folio-web ./web
# The API is reached at /api (nginx proxies it), so NEXT_PUBLIC_API_URL defaults to /api. It is inlined at build time.
# NODE_IMAGE: node:22-alpine by default; node:22-slim also works (local fallback when the alpine pull fails).
ARG NODE_IMAGE=node:22-alpine
FROM ${NODE_IMAGE} AS deps
RUN corepack enable
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN --mount=type=cache,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile

FROM ${NODE_IMAGE} AS build
RUN corepack enable
WORKDIR /app
ARG NEXT_PUBLIC_API_URL=/api
ARG NEXT_PUBLIC_MOCK=0
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_PUBLIC_MOCK=$NEXT_PUBLIC_MOCK NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN pnpm build

FROM ${NODE_IMAGE} AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=80
# compose's nginx proxies to web:80; Docker lets non-root bind low ports (ip_unprivileged_port_start=0)
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD ["node", "-e", "fetch('http://127.0.0.1:80/about').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node", "server.js"]
