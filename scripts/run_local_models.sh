#!/usr/bin/env bash
# Start the offline model services Athena needs and check they answer.
#   - whisper-server (whisper.cpp) on 127.0.0.1:8178 with an OpenAI-compatible path
#   - Ollama on 127.0.0.1:11434 (must already be installed and running)
set -euo pipefail

WHISPER_MODEL="${WHISPER_MODEL:-$HOME/.athena-models/ggml-small.en.bin}"
WHISPER_PORT="${WHISPER_PORT:-8178}"
LOG_DIR="${LOG_DIR:-$HOME/.athena-models}"
# Clinical vocabulary prompt: improves recognition of drug and biomarker names.
WHISPER_PROMPT="${WHISPER_PROMPT:-Oncology dictation. Terms: HER2, ECOG, KPS, ER, PR, Ki-67, PIK3CA, EGFR, ERBB2, palbociclib, ribociclib, abemaciclib, letrozole, anastrozole, fulvestrant, alpelisib, trastuzumab deruxtecan, capecitabine, RECIST, progressive disease.}"

if ! command -v whisper-server >/dev/null; then
  echo "whisper-server not found: brew install whisper-cpp" >&2; exit 1
fi
if [ ! -f "$WHISPER_MODEL" ]; then
  echo "Whisper model missing at $WHISPER_MODEL" >&2; exit 1
fi

if curl -s "http://127.0.0.1:${WHISPER_PORT}/" >/dev/null 2>&1; then
  echo "whisper-server already running on :${WHISPER_PORT}"
else
  nohup whisper-server --host 127.0.0.1 --port "$WHISPER_PORT" \
    -m "$WHISPER_MODEL" --inference-path /v1/audio/transcriptions \
    --prompt "$WHISPER_PROMPT" >"$LOG_DIR/whisper-server.log" 2>&1 &
  for _ in $(seq 1 30); do
    curl -s "http://127.0.0.1:${WHISPER_PORT}/" >/dev/null 2>&1 && break
    sleep 1
  done
  echo "whisper-server started on :${WHISPER_PORT} (log: $LOG_DIR/whisper-server.log)"
fi

if ! curl -s http://127.0.0.1:11434/api/tags >/dev/null; then
  echo "Ollama is not running: start the Ollama app or 'ollama serve'" >&2; exit 1
fi
for m in "hf.co/MaziyarPanahi/BioMistral-7B-GGUF:Q4_K_M" "qwen2.5:7b" "qwen2.5vl:7b"; do
  if ollama list | awk '{print $1}' | grep -qx "$m"; then
    echo "ok   $m"
  else
    echo "MISSING $m  (ollama pull $m)"
  fi
done
