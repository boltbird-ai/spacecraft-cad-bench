FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git procps libglu1-mesa libgl1 libxcursor1 libxft2 libxinerama1 libxrender1 libgomp1 \
      libfontconfig1 libegl1 libvulkan1 mesa-vulkan-drivers fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
COPY grader /opt/bracketcheck
RUN pip install --no-cache-dir uv==0.9.18 && uv venv -q /opt/check \
 && uv pip install -q --python /opt/check/bin/python /opt/bracketcheck \
 && ln -s /opt/check/bin/bracketcheck /usr/local/bin/bracketcheck
ENV PATH=/root/.local/bin:$PATH MKL_NUM_THREADS=4 OMP_NUM_THREADS=4
