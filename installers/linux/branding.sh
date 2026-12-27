#!/usr/bin/env bash

_dexcode_ui_blue=""
_dexcode_ui_accent=""
_dexcode_ui_success=""
_dexcode_ui_warning=""
_dexcode_ui_error=""
_dexcode_ui_muted=""
_dexcode_ui_reset=""

if [[ -t 1 && -z "${NO_COLOR+x}" && "${TERM:-}" != "dumb" ]] &&
    command -v tput >/dev/null 2>&1; then
    _dexcode_ui_colors="$(tput colors 2>/dev/null || printf '0')"
    if [[ "$_dexcode_ui_colors" =~ ^[0-9]+$ ]] && (( _dexcode_ui_colors >= 256 )); then
        _dexcode_ui_blue="$(printf '\033[1;38;5;33m')"
        _dexcode_ui_accent="$(printf '\033[38;5;39m')"
        _dexcode_ui_success="$(printf '\033[38;5;34m')"
        _dexcode_ui_warning="$(printf '\033[38;5;220m')"
        _dexcode_ui_error="$(printf '\033[38;5;160m')"
        _dexcode_ui_muted="$(printf '\033[38;5;244m')"
        _dexcode_ui_reset="$(tput sgr0 2>/dev/null || true)"
    elif [[ "$_dexcode_ui_colors" =~ ^[0-9]+$ ]] && (( _dexcode_ui_colors >= 8 )); then
        _dexcode_ui_blue="$(tput setaf 4 2>/dev/null || true)"
        _dexcode_ui_accent="$(tput setaf 6 2>/dev/null || true)"
        _dexcode_ui_success="$(tput setaf 2 2>/dev/null || true)"
        _dexcode_ui_warning="$(tput setaf 3 2>/dev/null || true)"
        _dexcode_ui_error="$(tput setaf 1 2>/dev/null || true)"
        _dexcode_ui_muted="$(tput dim 2>/dev/null || true)"
        _dexcode_ui_reset="$(tput sgr0 2>/dev/null || true)"
    fi
fi

dexcode_ui_message() {
    local role="$1"
    shift
    local color=""
    case "$role" in
        heading) color="$_dexcode_ui_blue" ;;
        accent) color="$_dexcode_ui_accent" ;;
        success) color="$_dexcode_ui_success" ;;
        warning) color="$_dexcode_ui_warning" ;;
        error) color="$_dexcode_ui_error" ;;
        muted) color="$_dexcode_ui_muted" ;;
    esac
    printf '%s%s%s\n' "$color" "$*" "$_dexcode_ui_reset"
}

dexcode_ui_banner() {
    local label="$1"
    local width=80
    local charmap=""
    if [[ -t 1 ]] && command -v tput >/dev/null 2>&1; then
        width="$(tput cols 2>/dev/null || printf '80')"
    fi
    [[ "$width" =~ ^[0-9]+$ ]] || width=80
    charmap="$(locale charmap 2>/dev/null || true)"

    if (( width >= 62 )) && [[ "$charmap" =~ [Uu][Tt][Ff]-8 ]]; then
        dexcode_ui_message heading "██████╗ ███████╗██╗  ██╗ ██████╗ ██████╗ ██████╗ ███████╗"
        dexcode_ui_message accent  "██╔══██╗██╔════╝╚██╗██╔╝██╔════╝██╔═══██╗██╔══██╗██╔════╝"
        dexcode_ui_message heading "██║  ██║█████╗   ╚███╔╝ ██║     ██║   ██║██║  ██║█████╗"
        dexcode_ui_message heading "██║  ██║██╔══╝   ██╔██╗ ██║     ██║   ██║██║  ██║██╔══╝"
        dexcode_ui_message accent  "██████╔╝███████╗██╔╝ ██╗╚██████╗╚██████╔╝██████╔╝███████╗"
        dexcode_ui_message heading "╚═════╝ ╚══════╝╚═╝  ╚═╝ ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝"
        dexcode_ui_message muted "              Developed by Abhinav"
    else
        dexcode_ui_message heading "DEXCODE"
        dexcode_ui_message muted "Developed by Abhinav"
    fi
    dexcode_ui_message accent "DEXCODE $label"
    printf '\n'
}
