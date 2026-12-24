#!/usr/bin/env bash
# Prepare a Linux or macOS machine for SENTINEL AI. Safe to run again: finished steps are kept.
# Usage: scripts/setup.sh [--runtime-dir DIR] [--torch auto|cpu|cu130] [--skip-frontend]
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
runtime_dir="$HOME/.sentinel-ai"  # heavy files and the virtual environment
torch=auto                        # auto picks a CUDA build when an NVIDIA driver is present
frontend=1
while [ $# -gt 0 ]; do
  case "$1" in
    --runtime-dir) runtime_dir="$2"; shift 2 ;;
    --torch) torch="$2"; shift 2 ;;
    --skip-frontend) frontend=0; shift ;;
    -h|--help) sed -n '2,3p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done
export PYTHONUTF8=1

if [ -f "$root/.env" ]; then
  # the existing configuration decides where the runtime directory is
  configured="$(sed -n 's/^SENTINEL_RUNTIME_DIR=//p' "$root/.env" | head -n 1 | tr -d '\r')"
  runtime_dir="${configured:-$runtime_dir}"
fi
case "$runtime_dir" in /*|[A-Za-z]:*) ;; *) runtime_dir="$root/$runtime_dir" ;; esac
venv="$runtime_dir/venv"

find_python() {
  for candidate in python3.13 python3.12 python3 python; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
      echo "$candidate"; return
    fi
  done
  echo "Python 3.12 or newer was not found." >&2
  return 1
}
venv_python() { if [ -x "$venv/Scripts/python.exe" ]; then echo "$venv/Scripts/python.exe"; else echo "$venv/bin/python"; fi; }

if [ ! -x "$(venv_python)" ]; then
  base="$(find_python)"
  echo "==> Create the virtual environment in $venv"
  mkdir -p "$runtime_dir"
  "$base" -m venv "$venv"
fi
python="$(venv_python)"
echo "==> Install uv"
"$python" -m pip install --quiet --disable-pip-version-check uv
echo "==> Install the Python packages (several GB with PyTorch)"
"$python" -m uv pip install --python "$python" --torch-backend "$torch" -r "$root/requirements-dev.txt"
echo "==> Create .env"
"$python" "$root/scripts/create_env.py" --runtime-dir "$runtime_dir"

if [ "$frontend" = 1 ]; then
  command -v npm >/dev/null || { echo "npm was not found. Install Node.js 22 or use --skip-frontend." >&2; exit 1; }
  echo "==> Install the frontend packages"
  npm --prefix "$root/frontend" ci --no-audit --no-fund
fi

cat <<EOF

Ready. Next steps, from $root:
  py="$python"
  "\$py" scripts/dev.py db init            # only without a PostgreSQL server of your own
  "\$py" -m alembic upgrade head
  "\$py" -m ml_engine.data.download        # public data, resumable
  "\$py" -m ml_engine.data.ingest
  "\$py" -m mlops.train --pipeline all
  "\$py" scripts/dev.py                    # http://localhost:5173
EOF
