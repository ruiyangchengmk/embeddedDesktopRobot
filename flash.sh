#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "$0")"

if [[ -n "${IDF_PATH:-}" && -f "${IDF_PATH}/export.sh" ]]; then
    # shellcheck disable=SC1090
    source "${IDF_PATH}/export.sh" >/dev/null
fi

if command -v idf.py >/dev/null 2>&1; then
    IDF_PY="$(command -v idf.py)"
elif [[ -n "${IDF_PATH:-}" && -f "${IDF_PATH}/tools/idf.py" ]]; then
    IDF_PY="${IDF_PATH}/tools/idf.py"
else
    echo "ERROR: idf.py not found. Install ESP-IDF 6.x and source export.sh first." >&2
    exit 1
fi

detect_port() {
    if [[ -n "${ESP_PORT:-}" ]]; then
        printf '%s\n' "${ESP_PORT}"
        return
    fi

    local candidate
    for candidate in /dev/cu.usbmodem* /dev/cu.SLAB_USBtoUART* /dev/ttyACM* /dev/ttyUSB*; do
        if [[ -e "${candidate}" ]]; then
            printf '%s\n' "${candidate}"
            return
        fi
    done

    echo "ERROR: serial port not found. Set ESP_PORT explicitly." >&2
    exit 1
}

command_name="${1:-all}"
case "${command_name}" in
    build)
        "${IDF_PY}" build
        ;;
    flash)
        "${IDF_PY}" -p "$(detect_port)" build flash
        ;;
    monitor)
        "${IDF_PY}" -p "$(detect_port)" monitor
        ;;
    all)
        "${IDF_PY}" -p "$(detect_port)" build flash monitor
        ;;
    *)
        echo "Usage: $0 [build|flash|monitor|all]" >&2
        exit 2
        ;;
esac
