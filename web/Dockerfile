# syntax=docker/dockerfile:1
# Build from the repository root: docker build -f web/Dockerfile .
FROM node:26-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY web .
RUN npm run build

# Caddy plays the part that CloudFront has in the cloud version: static files and one address for everything.
FROM caddy:2-alpine
COPY web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /web/dist /srv
EXPOSE 8080
USER 1000
