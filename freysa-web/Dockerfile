# syntax=docker/dockerfile:1

# ── Stage 1: build the static site ───────────────────────────────────────────
FROM node:22-alpine AS build
WORKDIR /app
# Install deps against the lockfile first (better layer caching).
COPY package.json package-lock.json ./
RUN npm ci
# Build the Vite app -> /app/dist
COPY . .
RUN npm run build

# ── Stage 2: serve the static files with nginx on Cloud Run's $PORT ───────────
FROM nginx:alpine AS runtime
# The built, self-contained static assets (no Node, no deps at runtime).
COPY --from=build /app/dist /usr/share/nginx/html
# Site config templated with ${PORT}. The nginx image's entrypoint runs
# envsubst over /etc/nginx/templates/*.template into /etc/nginx/conf.d/ before
# starting nginx, so ${PORT} is filled from the env while nginx's own $uri etc.
# are left intact.
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
# Cloud Run injects PORT (defaults to 8080); this default lets it run locally too.
ENV PORT=8080
EXPOSE 8080
# Keep the base image's entrypoint (it renders the template); this is its CMD.
CMD ["nginx", "-g", "daemon off;"]
