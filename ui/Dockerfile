# Keep in step with node and pnpm in mise.toml
FROM node:24.22.1-bookworm-slim AS deps
RUN npm install --global pnpm@11.28.7
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .

# Tilt runs this stage: Vite serves the source that Tilt syncs
FROM deps AS dev
# Vite writes its cache below node_modules
RUN chown -R 1000:1000 /app
USER 1000
CMD ["./node_modules/.bin/vite", "--host", "--port", "8080"]

FROM deps AS build
RUN pnpm build

FROM nginxinc/nginx-unprivileged:stable AS production
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html/integrations/matrix/ui
