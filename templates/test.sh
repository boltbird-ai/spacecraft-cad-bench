#!/bin/bash
# Score /app/design.step. The reward is 1 when every automatic requirement holds, else 0.
mkdir -p /logs/verifier
timeout 1500 bracketcheck /app/design.step --problem /tests/case/problem.json --out /logs/verifier/report.json > /logs/verifier/check.log 2>&1
python3 -I /tests/reward.py /logs/verifier/report.json /logs/verifier/reward.json
