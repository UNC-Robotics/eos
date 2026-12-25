#!/bin/bash
# Opens one fluid simulation page of the color lab in its own headless Chromium.
# The drivers of eos-examples call Python's webbrowser module, which honours $BROWSER.
# SIM_GPU=1 renders on an NVIDIA GPU (container started with --gpus all -e NVIDIA_DRIVER_CAPABILITIES=all).
# Otherwise Mesa's llvmpipe renders the pages on the CPU, about five times faster than Chromium's SwiftShader.
# The low priority keeps EOS and its optimizers responsive on few cores.
# SIM_WINDOW is the window size.
[ "${SIM_GPU:-0}" = 1 ] && export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
url="${1// /%20}"
profile="$(mktemp -d)"
debug_port=$(( 9300 + ${url##*port=} % 100 ))
LP_NUM_THREADS="${LP_NUM_THREADS:-0}" nohup nice -n 15 chromium --headless=new --no-sandbox --disable-dev-shm-usage --no-first-run \
  --user-data-dir="${profile}" --remote-debugging-port="${debug_port}" --remote-allow-origins='*' \
  --use-angle="${SIM_ANGLE:-gl-egl}" --ignore-gpu-blocklist \
  --disable-background-timer-throttling --disable-renderer-backgrounding \
  --disable-backgrounding-occluded-windows \
  --window-size="${SIM_WINDOW:-500,403}" "${url}" > "${profile}/chromium.log" 2>&1 &
