# text-to-cad: the `cad` command and its agent skills, as the project ships them.
ENV DO_NOT_TRACK=1 CAD_UPDATE_CHECK=0
RUN uv tool install cad==0.11.31 \
 && git init -q /tmp/t2c && cd /tmp/t2c \
 && git fetch -q --depth 1 https://github.com/earthtojake/text-to-cad 411d5af5c48457e369dba503c312a119998e929f && git checkout -q FETCH_HEAD \
 && mkdir -p /skills && cp -r skills/cad skills/fea /skills/ && rm -rf /tmp/t2c
# Build and solve once, so everything it fetches on first use is in the image: agents run offline.
# cad keys that on uv's index settings, which Modal sets while it builds an image but not when it runs one.
COPY system/warm.py /tmp/warm/warm.py
RUN unset UV_INDEX UV_INDEX_URL UV_DEFAULT_INDEX UV_EXTRA_INDEX_URL && cd /tmp/warm && cad server start && cad run warm.py && cad step solve warm.step && cad server stop && rm -rf /tmp/warm
