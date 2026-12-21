# Build context is the repository root: npm workspaces and the lock file live there.
FROM node:26.15.1-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
COPY web/package.json web/package.json
COPY landing/package.json landing/package.json
RUN npm ci --workspace web --include-workspace-root
COPY web web
RUN npm run build --workspace web

FROM nginx:1.31-alpine
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/web/dist /usr/share/nginx/html/hub
# The Hub menu comes from registry.yaml, and every entry must answer `GET /manifest` (ADR-006).
COPY web/manifest.json /usr/share/nginx/html/manifest.json
