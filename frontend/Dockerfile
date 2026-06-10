# --- build stage ---
FROM node:20-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# --- serve stage ---
FROM nginx:1.27-alpine
# NGINX_CONF selects the upstream topology:
#   nginx.conf      (default) -> proxies to compose service "app"  (docker-compose)
#   nginx.prod.conf           -> proxies to 127.0.0.1:8000         (ECS same-task)
ARG NGINX_CONF=nginx.conf
COPY ${NGINX_CONF} /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
