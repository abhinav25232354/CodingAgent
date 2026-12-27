#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd -- "$script_dir/../.." && pwd)"
data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}/dexcode"
install_dir="$data_home/dexcode"
bin_dir="$HOME/.local/bin"
launcher="$bin_dir/dexcode"
install_marker="$install_dir/.dexcode-managed"

if [[ -r /etc/os-release ]]; then
    . /etc/os-release
else
    echo "ERROR: Cannot identify this Linux distribution (/etc/os-release is missing)." >&2
    exit 1
fi

is_wsl=0
if [[ -n "${WSL_DISTRO_NAME:-}" ]] || grep -qi microsoft /proc/version 2>/dev/null; then
    is_wsl=1
fi

case " ${ID:-} ${ID_LIKE:-} " in
    *ubuntu*|*debian*) ;;
    *)
        if (( is_wsl == 0 )) || ! command -v apt-get >/dev/null 2>&1; then
            echo "ERROR: Supported systems are Ubuntu, Debian, and Ubuntu/Debian on WSL." >&2
            exit 1
        fi
        ;;
esac

if [[ -e "$launcher" ]] && ! grep -Fq '# DexCode managed launcher' "$launcher"; then
    echo "ERROR: Refusing to overwrite the existing command at $launcher." >&2
    echo "Remove or rename that command first, then rerun this installer." >&2
    exit 1
fi

if [[ -d "$install_dir" && ! -f "$install_marker" ]] &&
    [[ -n "$(find "$install_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    echo "ERROR: Refusing to replace unrecognized files in $install_dir." >&2
    echo "Move or back up that directory, then rerun this installer." >&2
    exit 1
fi

mkdir -p "$install_dir" "$bin_dir" "$config_home"

if [[ -f "$project_root/dist/dexcode" ]]; then
    echo "Installing standalone DexCode build..."
    install -m 755 "$project_root/dist/dexcode" "$install_dir/dexcode"
    rm -rf -- "$install_dir/venv"
else
    if ! command -v python3 >/dev/null 2>&1; then
        echo "ERROR: Python 3.10+ is required because no dist/dexcode executable was found." >&2
        echo "On Ubuntu/Debian, install it with: sudo apt update && sudo apt install python3 python3-venv" >&2
        exit 1
    fi
    if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
        echo "ERROR: Python 3.10 or newer is required." >&2
        exit 1
    fi
    if ! python3 -m venv "$install_dir/venv"; then
        echo "ERROR: Could not create a virtual environment." >&2
        echo "On Ubuntu/Debian, install the venv module with: sudo apt install python3-venv" >&2
        exit 1
    fi
    rm -f -- "$install_dir/dexcode"
    echo "Installing DexCode and document-tool dependencies in its private virtual environment..."
    if ! "$install_dir/venv/bin/python" -m pip install --upgrade pip; then
        echo "ERROR: Could not prepare pip in DexCode's virtual environment." >&2
        exit 1
    fi
    if ! (
        cd -- "$project_root"
        "$install_dir/venv/bin/python" -m pip install --force-reinstall '.[docs]'
    ); then
        echo "ERROR: Could not install DexCode or its dependencies." >&2
        exit 1
    fi
fi

for config_file in settings.json system_prompts.json; do
    if [[ ! -e "$config_home/$config_file" && -f "$project_root/settings/$config_file" ]]; then
        cp -- "$project_root/settings/$config_file" "$config_home/$config_file"
    fi
done

cat > "$launcher" <<'LAUNCHER'
#!/usr/bin/env sh
set -eu
# DexCode managed launcher
app_home="${XDG_DATA_HOME:-$HOME/.local/share}/dexcode"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}/dexcode"
if [ -f "$config_home/settings.json" ]; then
    DEXCODE_CONFIG_DIR="$config_home"
    export DEXCODE_CONFIG_DIR
fi
if [ -x "$app_home/dexcode" ]; then
    exec "$app_home/dexcode" "$@"
fi
exec "$app_home/venv/bin/dexcode" "$@"
LAUNCHER
chmod 755 "$launcher"
touch "$install_marker"

profile="$HOME/.profile"
start_marker="# >>> DexCode PATH >>>"
if ! grep -Fqx "$start_marker" "$profile" 2>/dev/null; then
    {
        printf '\n%s\n' "$start_marker"
        printf '%s\n' 'case ":$PATH:" in'
        printf '%s\n' '    *":$HOME/.local/bin:"*) ;;'
        printf '%s\n' '    *) PATH="$HOME/.local/bin:$PATH" ;;'
        printf '%s\n' 'esac'
        printf '%s\n' 'export PATH'
        printf '%s\n' '# <<< DexCode PATH <<<'
    } >> "$profile"
fi

echo "DexCode installed for user $USER."
echo "Install directory: $install_dir"
echo "User config: $config_home"
echo "Command: $launcher"
"$launcher" --version

echo
echo "Checking Ollama and the configured model..."
if "$launcher" --check; then
    echo "Ollama is ready."
else
    echo "DexCode is installed, but Ollama or its configured model needs attention."
    echo "No model was downloaded. Follow the instructions above, then run 'dexcode --check'."
fi

echo
echo "Open a new terminal, then run DexCode from a project directory:"
echo "  cd ~/projects/my-app"
echo "  dexcode"
echo "To use the command in this terminal, run: export PATH=\"$bin_dir:\$PATH\""
