# SS Neural web server: builds the React app, then Caddy serves it over HTTPS
# and forwards /api and /ws to the backend (config: deploy/Caddyfile).

# ---- build ----
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# ---- serve ----
FROM caddy:2-alpine
COPY --from=build /app/dist /srv
EXPOSE 80 443 443/udp
