FROM node:22-alpine AS build
WORKDIR /workspace
COPY package.json package-lock.json tsconfig.base.json ./
COPY apps/admin-web/package.json apps/admin-web/
COPY apps/mobile-web/package.json apps/mobile-web/
COPY packages/api-client/package.json packages/api-client/
COPY packages/shared-types/package.json packages/shared-types/
RUN npm ci
COPY apps apps
COPY packages packages
ARG VITE_MES_LAN_BIND
RUN npm run build

FROM nginx:1.28-alpine
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /workspace/apps/admin-web/dist/ /usr/share/nginx/html/
COPY --from=build /workspace/apps/mobile-web/dist/ /usr/share/nginx/html/mobile/
