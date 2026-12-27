#!/usr/bin/env bash
set -euo pipefail

data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}/dexcode"
install_dir="$data_home/dexcode"
install_marker="$install_dir/.dexcode-managed"
launcher="$HOME/.local/bin/dexcode"
profile="$HOME/.profile"
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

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
dexcode_ui_banner "UNINSTALLER"

dexcode_ui_message heading "Uninstalling DexCode for the current user..."
if [[ -e "$launcher" ]] && [[ -f "$launcher" ]] && grep -Fq '# DexCode managed launcher' "$launcher"; then
    rm -f -- "$launcher"
elif [[ -e "$launcher" ]]; then
    dexcode_ui_message warning "Leaving an unrecognized command at $launcher untouched."
fi
if [[ -f "$install_marker" ]]; then
    rm -rf -- "$install_dir/venv"
    rm -f -- "$install_dir/dexcode" "$install_marker"
    if ! rmdir -- "$install_dir" 2>/dev/null; then
        dexcode_ui_message warning "Keeping unrecognized files in $install_dir."
    fi
elif [[ -d "$install_dir" ]]; then
    dexcode_ui_message warning "Leaving unrecognized files in $install_dir untouched."
fi

if [[ -f "$profile" ]] && grep -Fqx '# >>> DexCode PATH >>>' "$profile"; then
    cleaned_profile="$(mktemp "${profile}.dexcode.XXXXXX")"
    awk '
        $0 == "# >>> DexCode PATH >>>" { skip = 1; next }
        $0 == "# <<< DexCode PATH <<<" { skip = 0; next }
        !skip { print }
    ' "$profile" > "$cleaned_profile"
    cat "$cleaned_profile" > "$profile"
    rm -f -- "$cleaned_profile"
fi

if [[ -d "$config_home" ]]; then
    printf '%sUser settings are stored in "%s". Delete them? [y/N] %s' \
        "${_dexcode_ui_warning:-}" "$config_home" "${_dexcode_ui_reset:-}"
    read -r answer
    case "$answer" in
        y|Y|yes|YES)
            rm -rf -- "$config_home"
            dexcode_ui_message success "User settings removed."
            ;;
        *)
            dexcode_ui_message muted "Keeping user settings."
            ;;
    esac
fi

dexcode_ui_message success "DexCode files and its PATH entry were removed."
dexcode_ui_message muted "Conversation history was only held in memory; no history file exists."
dexcode_ui_message success "Your project files were not touched."
