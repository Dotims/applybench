FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS packages
RUN pip install --no-cache-dir --root-user-action=ignore uv==0.13.15
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
# The library that drives a browser is larger than all the rest, and the service needs none.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra service --no-install-project --no-install-package playwright
COPY README.md LICENSE ./
COPY src src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra service --no-editable --no-install-package playwright


FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS service
COPY --from=packages /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 19400
ENTRYPOINT ["python", "-m", "applybench.service"]
CMD ["start", "--host", "0.0.0.0"]


FROM packages AS data
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable
COPY results results
RUN .venv/bin/applybench export results/* --out /data


FROM node:26-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33 AS pages
RUN npm install --global pnpm@12.29.0
WORKDIR /site
COPY site/package.json site/pnpm-lock.yaml ./
RUN --mount=type=cache,target=/pnpm pnpm install --frozen-lockfile --store-dir /pnpm
COPY site ./
COPY --from=data /data public/data
RUN pnpm build


FROM nginx:1.31-alpine@sha256:a3554c0d0b48177b1413c26e01f695334428020d9df01243fbae3e11cfd17417 AS site
COPY deploy/nginx.conf /etc/nginx/nginx.conf
COPY --from=pages /site/dist /srv
USER nginx
EXPOSE 19401
