ARG HERMES_IMAGE=nousresearch/hermes-agent:stable
FROM ${HERMES_IMAGE}
USER root
WORKDIR /opt/videostudio
COPY requirements.txt ./
RUN /usr/bin/python3 -m venv .venv && .venv/bin/python -m pip install --no-cache-dir -r requirements.txt
COPY renderer/package*.json ./renderer/
RUN npm ci --prefix renderer --no-fund --no-audit
COPY agents agents
COPY style-library style-library
COPY schemas schemas
COPY tools tools
COPY providers providers
COPY renderer/src renderer/src
COPY renderer/render.mjs renderer/tsconfig.json renderer/
COPY config.yaml studio.py pipeline.py jobs.py orchestrator.py ./
COPY integrations/hermes/SKILL.md /opt/hermes/skills/creative/videostudio/SKILL.md
# Remotion writes its webpack cache and, on Linux, browser files in the renderer.
RUN mkdir -p projects assets && chown -R hermes:hermes renderer projects assets
WORKDIR /opt/hermes
