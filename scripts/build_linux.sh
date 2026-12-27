#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
build_root="$project_root/.venv-build"

if [[ "$(uname -s)" != Linux ]]; then
    echo "ERROR: Build the Linux executable on Linux or WSL." >&2
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: Python 3.10+ is required to build DexCode." >&2
    exit 1
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "ERROR: Python 3.10 or newer is required." >&2
    exit 1
fi

python3 -m venv "$build_root"
"$build_root/bin/python" -m pip install --upgrade pip
(
    cd -- "$project_root"
    "$build_root/bin/python" -m pip install '.[docs,installer]'
)

mkdir -p "$project_root/build/pyinstaller/work" "$project_root/dist"
"$build_root/bin/python" -m PyInstaller \
    --noconfirm \
    --clean \
    --onefile \
    --console \
    --name dexcode \
    --specpath "$project_root/build/pyinstaller" \
    --workpath "$project_root/build/pyinstaller/work" \
    --distpath "$project_root/dist" \
    --add-data "$project_root/src/offline_assistant/resources:offline_assistant/resources" \
    --collect-all prompt_toolkit \
    --collect-all wcwidth \
    --collect-all pypdf \
    --collect-all docx \
    "$project_root/main.py"

"$project_root/dist/dexcode" --version

echo "Built: $project_root/dist/dexcode"
echo "Include this executable with installers/linux/install.sh for a Python-free install."
