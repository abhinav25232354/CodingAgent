#!/usr/bin/env bash
set -euo pipefail

data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}/dexcode"
install_dir="$data_home/dexcode"
install_marker="$install_dir/.dexcode-managed"
launcher="$HOME/.local/bin/dexcode"
profile="$HOME/.profile"

if [[ -e "$launcher" ]] && [[ -f "$launcher" ]] && grep -Fq '# DexCode managed launcher' "$launcher"; then
    rm -f -- "$launcher"
elif [[ -e "$launcher" ]]; then
    echo "Leaving an unrecognized command at $launcher untouched."
fi
if [[ -f "$install_marker" ]]; then
    rm -rf -- "$install_dir/venv"
    rm -f -- "$install_dir/dexcode" "$install_marker"
    if ! rmdir -- "$install_dir" 2>/dev/null; then
        echo "Keeping unrecognized files in $install_dir."
    fi
elif [[ -d "$install_dir" ]]; then
    echo "Leaving unrecognized files in $install_dir untouched."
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
    printf 'User settings are stored in "%s". Delete them? [y/N] ' "$config_home"
    read -r answer
    case "$answer" in
        y|Y|yes|YES)
            rm -rf -- "$config_home"
            echo "User settings removed."
            ;;
        *)
            echo "Keeping user settings."
            ;;
    esac
fi

echo "DexCode files and its PATH entry were removed."
echo "Conversation history was only held in memory; no history file exists."
echo "Your project files were not touched."
