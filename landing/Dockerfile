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
COPY landing/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/landing/dist /usr/share/nginx/html
