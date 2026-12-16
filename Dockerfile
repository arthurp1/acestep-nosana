# ACE-Step 1.5 and Music Flamingo, installed ahead of time. Installing at boot took 5 minutes on
# a good Nosana node and more than 15 on the A6000 market's one slow node, every single wake,
# while a node keeps a pulled image for 24 hours: the second wake on a node starts in seconds.
# The weights are not in here. ACE's come in as a Nosana HF resource (also cached on the node),
# Music Flamingo's are fetched after ACE serves, so a take never waits on the describer.
FROM nvcr.io/nvidia/cuda:12.8.1-runtime-ubuntu22.04
ENV DEBIAN_FRONTEND=noninteractive PATH=/root/.local/bin:$PATH UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 \
    TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
      python3 ca-certificates curl git build-essential ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/* \
    && curl -LsSf https://astral.sh/uv/install.sh | sh
ARG ACESTEP_REV=2e59c9d00d62c86ddb3d3b779203a20663f001f7
RUN git clone -q https://github.com/ace-step/ACE-Step-1.5 /app && cd /app && git checkout -q "$ACESTEP_REV" \
    && uv sync --frozen --no-dev --python 3.11 && uv cache clean
# Its own venv: ACE pins its own transformers, Music Flamingo needs 5.x.
RUN uv venv -q /mf --python 3.11 \
    && uv pip install -q --python /mf/bin/python --index-strategy unsafe-best-match \
       --extra-index-url https://download.pytorch.org/whl/cu128 \
       "torch==2.8.*" "transformers==5.27.*" accelerate bitsandbytes soundfile soxr fastapi uvicorn python-multipart \
    && uv cache clean
COPY boot.sh status.py mf_server.py /opt/acestep/
ENTRYPOINT ["/bin/bash", "/opt/acestep/boot.sh"]
