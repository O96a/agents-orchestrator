FROM node:20-alpine

WORKDIR /app

# Install dependencies first (layer cache)
COPY package.json ./
RUN npm install --omit=dev

# Application source
COPY src/ ./src/

# Auth state volume — persists QR authentication between restarts
VOLUME ["/app/auth_info_baileys"]

EXPOSE 3002

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD wget -qO- http://localhost:3002/ | grep -q '"status":"connected"' || exit 1

CMD ["node", "src/index.js"]
