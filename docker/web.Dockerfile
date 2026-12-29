# Vite development server.
FROM node:24-slim

# Keep in step with "packageManager" in package.json.
RUN npm install --global pnpm@12.31.0 && install -d -o node -g node /app
WORKDIR /app
USER node

# Install packages first, so code changes don't reinstall them.
COPY --chown=node:node package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.base.json ./
COPY --chown=node:node apps/web/package.json apps/web/
COPY --chown=node:node packages/api-client/package.json packages/api-client/
RUN pnpm install --frozen-lockfile --filter "@tarn/web..."

COPY --chown=node:node packages/api-client packages/api-client
COPY --chown=node:node apps/web apps/web

WORKDIR /app/apps/web
EXPOSE 5173
CMD ["node_modules/.bin/vite", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]
