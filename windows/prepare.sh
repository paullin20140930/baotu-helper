#!/bin/sh
# Run on Linux or macOS with Python 3.11 and pip, from a clean checkout.
set -eu
cd "$(dirname "$0")/.."
build=dist/suite-build
mkdir -p "$build"
python -m pip install --target "$build/compiler" ziglang==0.13.0
python -m pip download --require-hashes --no-deps --only-binary=:all: \
  --platform win_amd64 --python-version 38 --abi cp38 --implementation cp \
  -r windows/requirements.lock -d "$build"
curl --fail --location --retry 3 --output "$build/python.tar.gz" \
  'https://releases.astral.sh/github/python-build-standalone/releases/download/20241002/cpython-3.8.20%2B20241002-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
echo "ec2f723dcfbf09581578a716c05cc67823a43d77111e6dd9e0d1557ccc6dcbf3  $build/python.tar.gz" | shasum -a 256 -c -
sh windows/build.sh
python tools/package_assistant.py
