#!/usr/bin/env bash
# Check every service the demo needs and warm the local models, so the first
# live request isn't slow. Run after reset_demo.sh and with the API started.
set -uo pipefail
cd "$(dirname "$0")/.."

ok() { printf '  \033[32mok\033[0m   %s\n' "$1"; }
bad() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; FAILED=1; }
FAILED=0

echo "Services"
docker exec athena-test-pg pg_isready -U athena >/dev/null 2>&1 && ok "Postgres (athena-test-pg)" || bad "Postgres: docker start athena-test-pg"
docker exec falkordb redis-cli -e GRAPH.QUERY harness_check "MATCH (t:Trial) RETURN count(t)" >/dev/null 2>&1 \
  && ok "FalkorDB harness_check graph" || bad "FalkorDB: docker start falkordb"
docker exec falkordb redis-cli GRAPH.QUERY harness_check "MATCH (p:AccessPathway) RETURN count(p)" 2>/dev/null | grep -qE '^[1-9]' \
  && ok "access pathways loaded" || bad "access pathways: re-run demo/reset_demo.sh"
curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/api/auth/me | grep -q 401 \
  && ok "Athena API on :8000" || bad "API: demo/run_demo_api.sh"
curl -s -o /dev/null http://localhost:5180/ && ok "Web app on :5180" || bad "Web app: cd web && npx vite --port 5180"
curl -s http://127.0.0.1:8178/ >/dev/null 2>&1 && ok "whisper-server on :8178" || bad "Whisper: scripts/run_local_models.sh"
curl -s http://127.0.0.1:11434/api/tags >/dev/null && ok "Ollama" || bad "Ollama: open the Ollama app"

echo "Warming models (first load takes a few seconds each)"
for m in "hf.co/MaziyarPanahi/BioMistral-7B-GGUF:Q4_K_M" "qwen2.5vl:7b" "qwen2.5:7b"; do  # last one stays loaded: qwen2.5 serves text extraction, voice and Ask
  start=$(date +%s)
  curl -s http://127.0.0.1:11434/api/generate -d "{\"model\":\"$m\",\"prompt\":\"ok\",\"stream\":false,\"options\":{\"num_predict\":1}}" >/dev/null \
    && ok "$m warm ($(( $(date +%s) - start ))s)" || bad "$m did not answer"
done
say -o /tmp/athena-preflight.aiff "ECOG is one" 2>/dev/null && ffmpeg -loglevel error -y -i /tmp/athena-preflight.aiff -ar 16000 -ac 1 /tmp/athena-preflight.wav \
  && curl -s -F file=@/tmp/athena-preflight.wav -F response_format=json http://127.0.0.1:8178/v1/audio/transcriptions | grep -qi "one\|1" \
  && ok "Whisper transcribes" || bad "Whisper did not transcribe the test phrase"

echo "Demo files"
[ -f demo/case_breast01/01_pathology_scanned.jpg ] && ok "demo documents present" || bad "run: python demo/build_demo_case.py"
[ -f demo/.env.demo.local ] && ok "demo doctor credentials in demo/.env.demo.local" || bad "run demo/reset_demo.sh"

[ "$FAILED" = 0 ] && echo "Ready." || { echo "Fix the FAIL lines above."; exit 1; }
