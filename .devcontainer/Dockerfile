FROM mcr.microsoft.com/devcontainers/typescript-node:24-bookworm

# Keep in step with docker/python.Dockerfile.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install --yes --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# Keep in step with "packageManager" in package.json.
RUN npm install --global pnpm@12.31.0

# A new volume mounted here copies this folder's owner, so Claude Code can write to it.
RUN install --directory --owner=node --group=node --mode=700 /home/node/.claude
