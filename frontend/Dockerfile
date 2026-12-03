# ---- build
FROM node:20-alpine AS build
WORKDIR /app
ENV CYPRESS_INSTALL_BINARY=0
# Optional Microsoft Entra ID (MSAL) sign-in — baked into the bundle at build time
ARG VITE_AUTH_MODE=local
ARG VITE_ENTRA_CLIENT_ID=
ARG VITE_ENTRA_AUTHORITY=
ARG VITE_LOCAL_LOGIN=true
ENV VITE_AUTH_MODE=$VITE_AUTH_MODE VITE_ENTRA_CLIENT_ID=$VITE_ENTRA_CLIENT_ID VITE_ENTRA_AUTHORITY=$VITE_ENTRA_AUTHORITY VITE_LOCAL_LOGIN=$VITE_LOCAL_LOGIN
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# ---- serve (static SPA + reverse proxy to the API gateway, same origin => secure refresh cookie works)
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
