# Build context is the repository root: npm workspaces and the lock file live there.
FROM node:26.15.1-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
COPY web/package.json web/package.json
COPY landing/package.json landing/package.json
RUN npm ci --workspace landing --include-workspace-root
COPY landing landing
RUN npm run build --workspace landing

FROM nginx:1.31-alpine
# The entrypoint of nginx writes conf.d/default.conf from this at every start.
ENV HUB_PUBLIC_ORIGIN=https://localhost:8443
COPY landing/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/landing/dist /usr/share/nginx/html
