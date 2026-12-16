#!/usr/bin/env bash
# Runs on a Nosana node from the prebuilt image: everything is installed, so a boot is linking
# the weights, starting ACE-Step's REST API on 8001 behind ACESTEP_API_KEY, and the keyed status
# page on 8002. Music Flamingo starts once ACE serves, so it can never delay or break a take.
set -uo pipefail
LOG=/var/log/acestep.log; MFLOG=/var/log/mf.log; mkdir -p /var/log; : > $LOG; : > $MFLOG
phase() { echo "$1" > /tmp/phase; echo "== $1" >> $LOG; }
mfphase() { echo "$1" > /tmp/mf-phase; echo "== $1" >> $MFLOG; }
phase start; mfphase waiting
python3 /opt/acestep/status.py &

# The weights arrive as a Nosana resource, mounted where the deployment says (ACE_WEIGHTS) and
# possibly read-only. ACE looks for /app/checkpoints/<model>, so each model is linked in; one it
# cannot find there it downloads itself, which is the old, slow path and still works.
# Nosana lays an HF resource out as a hub cache (models--ACE-Step--Ace-Step1.5/snapshots/<rev>/),
# not as a plain folder, so the models are found inside the snapshot.
mkdir -p /app/checkpoints
if [ -n "${ACE_WEIGHTS:-}" ] && [ -d "$ACE_WEIGHTS" ]; then
  base="$ACE_WEIGHTS"
  snap=$(ls -d "$ACE_WEIGHTS"/models--*/snapshots/*/ 2>/dev/null | head -1)
  [ -n "$snap" ] && base="${snap%/}"
  echo "weights in $base: $(ls "$base" | tr '\n' ' ')" >> $LOG
  # The mount is read-only and ACE writes into a model's folder as it loads it (it copies its
  # modeling_*.py there), so a folder is rebuilt here: the large weight files are links into
  # the mount, everything else is a writable copy. Linking whole folders failed every take.
  for d in "$base"/*/; do
    [ -d "$d" ] || continue
    name=$(basename "$d")
    (cd "$d" && find -L . -type f) | while read -r f; do
      mkdir -p "/app/checkpoints/$name/$(dirname "$f")"
      case "$f" in
        *.safetensors|*.bin|*.pt|*.pth|*.ckpt|*.gguf) ln -sfn "$d$f" "/app/checkpoints/$name/$f" ;;
        *) cp -L "$d$f" "/app/checkpoints/$name/$f" && chmod u+w "/app/checkpoints/$name/$f" ;;
      esac
    done
  done
  echo "linked: $(ls /app/checkpoints | tr '\n' ' ')" >> $LOG
else
  echo "no ACE_WEIGHTS mount, ACE downloads its own" >> $LOG
fi

mf_setup() {
  until curl -sf -H "Authorization: Bearer $ACESTEP_API_KEY" http://127.0.0.1:8001/health >/dev/null; do sleep 5; done
  mfphase loading
  cd /opt/acestep && PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True /mf/bin/python -m uvicorn mf_server:app --host 127.0.0.1 --port 8003 >>$MFLOG 2>&1
  mfphase exited
}
mf_setup &
phase serve
cd /app && /app/.venv/bin/python -m acestep.api_server --host 0.0.0.0 --port 8001 >>$LOG 2>&1
phase exited
sleep infinity
