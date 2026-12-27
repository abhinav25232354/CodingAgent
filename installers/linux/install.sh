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

if [[ -r "$script_dir/branding.sh" ]]; then
    source "$script_dir/branding.sh"
else
    dexcode_ui_message() {
        shift
        printf '%s\n' "$*"
    }
    dexcode_ui_banner() {
        printf 'DEXCODE\nDeveloped by Abhinav\nDEXCODE %s\n\n' "$1"
    }
fi
dexcode_ui_banner "INSTALLER"

if [[ -r /etc/os-release ]]; then
    . /etc/os-release
else
    dexcode_ui_message error "ERROR: Cannot identify this Linux distribution (/etc/os-release is missing)." >&2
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
            dexcode_ui_message error "ERROR: Supported systems are Ubuntu, Debian, and Ubuntu/Debian on WSL." >&2
            exit 1
        fi
        ;;
esac

dexcode_ui_message heading "[1/5] Checking requirements"
if [[ -e "$launcher" ]] && ! grep -Fq '# DexCode managed launcher' "$launcher"; then
    dexcode_ui_message error "ERROR: Refusing to overwrite the existing command at $launcher." >&2
    dexcode_ui_message muted "Remove or rename that command first, then rerun this installer." >&2
    exit 1
fi

if [[ -d "$install_dir" && ! -f "$install_marker" ]] &&
    [[ -n "$(find "$install_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    dexcode_ui_message error "ERROR: Refusing to replace unrecognized files in $install_dir." >&2
    dexcode_ui_message muted "Move or back up that directory, then rerun this installer." >&2
    exit 1
fi

if [[ ! -f "$project_root/dist/dexcode" ]]; then
    if ! command -v python3 >/dev/null 2>&1; then
        dexcode_ui_message error "ERROR: Python 3.10+ is required because no dist/dexcode executable was found." >&2
        dexcode_ui_message muted "On Ubuntu/Debian, install it with: sudo apt update && sudo apt install python3 python3-venv" >&2
        exit 1
    fi
    if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
        dexcode_ui_message error "ERROR: Python 3.10 or newer is required." >&2
        exit 1
    fi
fi
dexcode_ui_message success "[1/5] Requirements verified."
dexcode_ui_message heading "[2/5] Preparing environment"
mkdir -p "$install_dir" "$bin_dir" "$config_home"
touch "$install_marker"

for config_file in settings.json system_prompts.json; do
    if [[ ! -e "$config_home/$config_file" && -f "$project_root/settings/$config_file" ]]; then
        cp -- "$project_root/settings/$config_file" "$config_home/$config_file"
    fi
done
dexcode_ui_message success "[2/5] Environment and user configuration are ready."

dexcode_ui_message heading "[3/5] Installing dependencies"
if [[ -f "$project_root/dist/dexcode" ]]; then
    dexcode_ui_message muted "Using standalone build; Python is not required."
    install -m 755 "$project_root/dist/dexcode" "$install_dir/dexcode"
    rm -rf -- "$install_dir/venv"
    [[ -x "$install_dir/dexcode" ]]
else
    if ! python3 -m venv "$install_dir/venv"; then
        dexcode_ui_message error "ERROR: Could not create a virtual environment." >&2
        dexcode_ui_message muted "On Ubuntu/Debian, install the venv module with: sudo apt install python3-venv" >&2
        exit 1
    fi
    rm -f -- "$install_dir/dexcode"
    dexcode_ui_message muted "Installing DexCode and document-tool dependencies in its private virtual environment..."
    if ! "$install_dir/venv/bin/python" -m pip install --upgrade pip; then
        dexcode_ui_message error "ERROR: Could not prepare pip in DexCode's virtual environment." >&2
        exit 1
    fi
    if ! (
        cd -- "$project_root"
        "$install_dir/venv/bin/python" -m pip install --force-reinstall '.[docs]'
    ); then
        dexcode_ui_message error "ERROR: Could not install DexCode or its dependencies." >&2
        exit 1
    fi
fi
dexcode_ui_message success "[3/5] Dependencies installed in DexCode's private environment."

dexcode_ui_message heading "[4/5] Configuring dexcode command"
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
[[ -x "$launcher" ]]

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
dexcode_ui_message success "[4/5] User command and PATH configuration are ready."

dexcode_ui_message heading "[5/5] Verifying installation"
version_output="$("$launcher" --version)"
printf '%s\n' "$version_output"
[[ -n "$version_output" ]]
dexcode_ui_message success "[5/5] DexCode launcher verified."
dexcode_ui_message success "DexCode installed for user $USER."
dexcode_ui_message muted "Install directory: $install_dir"
dexcode_ui_message muted "User config: $config_home"
dexcode_ui_message muted "Command: $launcher"

dexcode_ui_message heading "Checking Ollama and the configured model..."
if DEXCODE_NO_BANNER=1 "$launcher" --check; then
    dexcode_ui_message success "Ollama is ready."
else
    dexcode_ui_message warning "DexCode is installed, but 'dexcode --check' did not succeed."
    dexcode_ui_message muted "Review the diagnostic above, then run 'dexcode --check' after addressing it."
    dexcode_ui_message muted "DexCode never downloads Ollama or models automatically."
fi

dexcode_ui_message muted ""
dexcode_ui_message muted "Open a new terminal, then run DexCode from a project directory:"
dexcode_ui_message accent "  cd ~/projects/my-app"
dexcode_ui_message accent "  dexcode"
dexcode_ui_message muted "To use the command in this terminal, run: export PATH=\"$bin_dir:\$PATH\""
