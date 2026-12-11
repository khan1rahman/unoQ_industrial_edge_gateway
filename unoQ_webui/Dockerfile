FROM node:20-alpine AS builder
WORKDIR /app
COPY unoQ_webui/package.json ./
RUN npm install --no-audit --no-fund
COPY unoQ_webui/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY unoQ_webui/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/out /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
