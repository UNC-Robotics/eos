"""Talk to the fluid simulation pages over the Chrome DevTools protocol.

    python sim_page.py <pages> [dye resolution]

Waits until the pages are connected, optionally sets the "quality" entry of the page's own menu,
and reports the renderer and the frame rate of each page while all of them simulate a stirred fluid.
The page advances at most 1/60 s per frame, so below 60 frames/s the fluid runs slower than the clock.
"""

import asyncio
import json
import os
import sys
import urllib.request
from typing import Any

import websockets

FIRST_DEBUG_PORT = 9300 + 30

COUNT_FRAMES = """
new Promise(resolve => {
  let frames = 0, simulated = 0, start = performance.now(), last = Date.now();
  const tick = () => {
    const now = Date.now();
    simulated += Math.min((now - last) / 1000, 0.016666);
    last = now;
    frames += 1;
    const seconds = (performance.now() - start) / 1000;
    if (seconds >= %f) resolve({fps: frames / seconds, speed: simulated / seconds});
    else requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
})
"""


# Software rendering is slow, so without a GPU the page is spared some work:
# - the two vortex shader programs and the scratch texture, which it builds again in every frame, are kept;
# - after its color has been read it rests until the next "clear" command wipes the canvas (the swirl left
#   over from the previous mixture is frozen too);
# - with SIM_HIDDEN=1 it does not draw to the window, which nobody sees. The page of the paper's version reads
#   its color from a separate buffer; the page of the current version reads the window and must draw.
SAVE_WORK = """
(() => {
  if (window.savedPrograms) return 0;
  window.savedPrograms = new Map();
  const create = createProgram, remove = gl.deleteProgram.bind(gl);
  createProgram = (vertex, fragment) => {
    if (fragment !== vortexShader && fragment !== vortexCombinationShader) return create(vertex, fragment);
    if (!savedPrograms.has(fragment)) savedPrograms.set(fragment, create(vertex, fragment));
    return savedPrograms.get(fragment);
  };
  gl.deleteProgram = program => { if (![...savedPrograms.values()].includes(program)) remove(program); };

  const createBuffer = createFBO, vortex = applyVortexForce;
  const removeBuffer = gl.deleteFramebuffer.bind(gl), removeTexture = gl.deleteTexture.bind(gl);
  let scratch = null, inVortex = false;
  createFBO = (w, h, ...format) => {
    if (!inVortex) return createBuffer(w, h, ...format);
    if (!scratch || scratch.width !== w || scratch.height !== h) scratch = createBuffer(w, h, ...format);
    return scratch;
  };
  gl.deleteFramebuffer = buffer => { if (!scratch || buffer !== scratch.fbo) removeBuffer(buffer); };
  gl.deleteTexture = texture => { if (!scratch || texture !== scratch.texture) removeTexture(texture); };
  applyVortexForce = strength => { inVortex = true; try { vortex(strength); } finally { inVortex = false; } };

  const read = fluidSimWebSocket.performComputeAverageColor.bind(fluidSimWebSocket);
  const clear = fluidSimWebSocket.performClear.bind(fluidSimWebSocket);
  const draw = render, hidden = HIDDEN;
  const pixel = new Float32Array(4);
  render = target => {
    if (target || !(hidden || config.PAUSED)) draw(target);
    else if (!config.PAUSED) {  // wait for the frame, as drawing to the window would
      gl.bindFramebuffer(gl.FRAMEBUFFER, dye.read.fbo);
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.FLOAT, pixel);
    }
  };
  fluidSimWebSocket.performComputeAverageColor = () => { read(); config.PAUSED = true; };
  fluidSimWebSocket.performClear = () => { config.PAUSED = false; clear(); };
  return 1;
})()
"""


def page_socket(port: int) -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as reply:  # nosec B310
        pages = [page for page in json.load(reply) if page["type"] == "page" and "port=" in page["url"]]
    return pages[0]["webSocketDebuggerUrl"]


async def evaluate(port: int, expression: str) -> Any:
    async with websockets.connect(page_socket(port), max_size=None) as socket:
        params = {"expression": expression, "awaitPromise": True, "returnByValue": True}
        await socket.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": params}))
        while True:
            reply = json.loads(await socket.recv())
            if reply.get("id") == 1:
                if "exceptionDetails" in reply["result"]:
                    raise RuntimeError(json.dumps(reply["result"]["exceptionDetails"])[:500])
                return reply["result"]["result"].get("value")


async def wait_for_page(port: int) -> None:
    for _ in range(90):
        try:
            if await evaluate(
                port, "typeof fluidSimWebSocket === 'object' && fluidSimWebSocket.socket.readyState === 1"
            ):
                return
        except (OSError, IndexError, RuntimeError):
            pass
        await asyncio.sleep(1)
    raise TimeoutError(f"fluid simulation page on debug port {port} did not start")


async def main(pages: int, dye: int | None) -> None:
    ports = [FIRST_DEBUG_PORT + index for index in range(pages)]
    await asyncio.gather(*(wait_for_page(port) for port in ports))
    save_work = os.environ.get("SIM_GPU") != "1"  # on a GPU the pages stay as shipped
    if save_work:
        hidden = "true" if os.environ.get("SIM_HIDDEN") == "1" else "false"
        for port in ports:
            await evaluate(port, SAVE_WORK.replace("HIDDEN", hidden))
    if dye:
        for port in ports:
            await evaluate(port, f"guiControllers.DYE_RESOLUTION.setValue({dye}); initFramebuffers(); 1")
    for port in ports:
        await evaluate(port, "config.VORTEX_STRENGTH = 150; 1")
    speeds = await asyncio.gather(*(evaluate(port, COUNT_FRAMES % 15) for port in ports))
    for port, speed in zip(ports, speeds, strict=True):
        await evaluate(port, f"config.VORTEX_STRENGTH = 0; config.PAUSED = {str(save_work).lower()}; 1")
        info = await evaluate(
            port,
            "(() => { const e = gl.getExtension('WEBGL_debug_renderer_info');"
            " return [gl.getParameter(e.UNMASKED_RENDERER_WEBGL), canvas.width, canvas.height, dye.width, dye.height];"
            " })()",
        )
        print(
            f"[sim] page {port - FIRST_DEBUG_PORT + 1}: {speed['fps']:.1f} frames/s, fluid time / clock time "
            f"{speed['speed']:.2f}, canvas {info[1]}x{info[2]}, dye {info[3]}x{info[4]}, {info[0]}",
            flush=True,
        )


if __name__ == "__main__":
    page_count, *quality = [int(argument) for argument in sys.argv[1:] if argument]
    asyncio.run(main(page_count, quality[0] if quality else None))
