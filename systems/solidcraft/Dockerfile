# SolidCraft: its command line, MCP server and agent skills, as the project ships them.
RUN uv tool install solidcraft==0.78.0 && solidcraft --version \
 && ln -s /root/.cache/solidcraft/cli/0.78.0/solidcraft-cli /usr/local/bin/solidcraft-cli \
 && git init -q /tmp/sc && cd /tmp/sc \
 && git fetch -q --depth 1 --filter=blob:none https://github.com/tangency-labs/solidcraft 318a4414547e57c9b0b740f4b11eef6e08ffc9c9 \
 && git checkout -q FETCH_HEAD -- skills \
 && mkdir -p /skills && cp -r skills/solidcraft-modeling skills/solidcraft-editing skills/solidcraft-checking /skills/ && rm -rf /tmp/sc
