#!/bin/sh
set -eu

scripts=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
destination=${1:-"$PWD/jshs-workspace"}
case "$(uname -s):$(uname -m)" in
    Darwin:arm64) platform=macos-arm64 ;;
    Darwin:x86_64) platform=macos-x64 ;;
    *) echo 'Use Windows x64 or macOS for the JSHS setup.' >&2; exit 1 ;;
esac

if [ ! -f "$scripts/../runtime/.jshs-release.json" ]; then
    echo 'Use the assembled standalone JSHS workspace kit.' >&2
    exit 1
fi

cache="$destination/.setup-cache"
mkdir -p "$cache"
cache=$(CDPATH='' cd -- "$cache" && pwd)
read -r platform digest url <<EOF
$(grep "^$platform " "$scripts/uv-releases.txt")
EOF
wheel="$cache/uv-$digest.whl"
scratch=$(mktemp -d "$cache/boot.XXXXXXXX")
trap 'rm -f "$scratch/uv.whl" "$scratch/uv"; rmdir "$scratch"' EXIT

verify_wheel() {
    printf '%s  %s\n' "$digest" "$1" | shasum -a 256 -c -
}

if [ ! -f "$wheel" ]; then
    echo '[SETUP] Downloading the pinned uv package'
    curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --retry 2 --max-time 180 --output "$scratch/uv.whl" "$url"
    verify_wheel "$scratch/uv.whl"
    mv -f "$scratch/uv.whl" "$wheel"
fi
verify_wheel "$wheel"
uv="$scratch/uv"
unzip -p "$wheel" 'uv-0.13.12.data/scripts/uv' > "$uv"
chmod u+x "$uv"

unset TUSHARE_TOKEN TS_TOKEN
export UV_PYTHON_INSTALL_DIR="$cache/python"
export UV_CACHE_DIR="$cache/uv"
echo '[SETUP] Preparing managed Python 3.12'
"$uv" --no-config --no-progress run --no-project --managed-python --python 3.12 \
    python -I -B "$scripts/setup_workspace.py" --destination "$destination" --uv "$uv"
