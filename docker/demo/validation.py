"""Validation of this EOS version on the color_lab_sim package (section III-A of the paper).

Puts one mistake at a time into a copy of the authors' package and checks that EOS refuses to load it
(static) or refuses the task (runtime). The untouched package must load.

    python validation.py <folder with color_lab_sim>
"""

import logging
import multiprocessing
import os
import shutil
import sys
import tempfile
from pathlib import Path

from eos.configuration.configuration_manager import ConfigurationManager
from eos.configuration.entities.task_def import TaskDef
from eos.tasks.validation.task_validator import TaskValidator

PACKAGE = "color_lab_sim"
LAB = f"labs/{PACKAGE}/lab.yml"
PROTOCOL = "protocols/color_mixing_sim/protocol.yml"

# Each entry has a name, the file, the text to change and its replacement
STATIC = {
    "missing task parameter": (PROTOCOL, "      black_volume: eos_dynamic\n", ""),
    "unknown task parameter": (
        PROTOCOL,
        "      black_volume: eos_dynamic\n",
        "      black_volume: eos_dynamic\n      green_volume: 1\n",
    ),
    "device on a computer that is not in the lab": (
        LAB,
        "    computer: eos_computer\n",
        "    computer: missing_computer\n",
    ),
    "unknown device type": (LAB, "    type: color_station\n", "    type: color_statoin\n"),
    "device setting with the wrong type": (LAB, "      port: 5003\n", "      port: first\n"),
    "duplicate resource": (LAB, "  c_b:\n", "  c_a:\n"),
    "undeclared resource type": (LAB, "    type: beaker\n", "    type: beakr\n"),
    "device that is not in the lab": (PROTOCOL, "        name: robot_arm\n", "        name: robot_leg\n"),
    "reference to a missing output": (PROTOCOL, "red: analyze_color.red", "red: analyze_color.rde"),
    "reference to a missing task": (PROTOCOL, "red: analyze_color.red", "red: analyse_color.red"),
    "reference with the wrong data type": (PROTOCOL, "target_color: eos_dynamic", "target_color: analyze_color.red"),
    "circular dependency": (PROTOCOL, "    dependencies: []\n", "    dependencies: [store_container]\n"),
}
GOOD = {f"{color}_{kind}": 10.0 for color in ("cyan", "magenta", "yellow", "black") for kind in ("volume", "strength")}
GOOD |= {"mixing_time": 5, "mixing_speed": 150}
RUNTIME = {
    "value above the maximum": {"cyan_volume": 60.0},
    "value below the minimum": {"cyan_volume": -1.0},
    "wrong data type": {"mixing_time": "long"},
    "unresolved eos_dynamic": {"mixing_speed": "eos_dynamic"},
    "unknown parameter": {"green_volume": 1.0},
}
# EOS 0.31.0 accepts these two (YAML keeps the last of two equal keys, and a resource may have a type that is not
# listed under resource_types), so they are printed but not in the exit code; see REPLICATION_LOG.md
KNOWN_MISSES = {"duplicate resource", "undeclared resource type"}


def mix_task(parameters: dict) -> TaskDef:
    return TaskDef(
        name="mix",
        type="Mix Colors",
        devices={"color_station": {"lab_name": PACKAGE, "name": "color_station_1"}},
        resources={"beaker": "c_a"},
        parameters=parameters,
    )


def load(package: str, change: tuple[str, str, str] | None, parameters: dict, answer: multiprocessing.Queue) -> None:
    """Load a copy of the package with one change, validate one task, and answer with the error, if any."""
    logging.disable(logging.CRITICAL)
    user_dir = Path(tempfile.mkdtemp()) / "user"
    shutil.copytree(package, user_dir / PACKAGE)
    if change:
        file, old, new = change
        path = user_dir / PACKAGE / file
        text = path.read_text()
        if old not in text:
            answer.put(("setup", f"text to change not found in {file}"))
            return
        path.write_text(text.replace(old, new, 1))
    stage = "static"
    try:
        manager = ConfigurationManager(str(user_dir))
        manager.load_labs({PACKAGE})
        manager.load_protocols({"color_mixing_sim"})
        stage = "runtime"
        TaskValidator(manager).validate(mix_task(parameters))
    except Exception as error:  # EOS raises several exception types
        answer.put((stage, f"{type(error).__name__}: {' '.join(str(error).split())[:170]}"))
    else:
        answer.put((None, ""))


def attempt(change: tuple[str, str, str] | None, parameters: dict) -> tuple[str | None, str]:
    """EOS imports a package as a Python module, so every copy is loaded in its own process."""
    context = multiprocessing.get_context("fork")
    answer = context.Queue()
    process = context.Process(target=load, args=(sys.argv[1], change, parameters, answer))
    process.start()
    result = answer.get(timeout=120)
    process.join()
    return result


def main() -> int:
    stage, message = attempt(None, GOOD)
    print(f"[validation] untouched package and correct task: {'accepted' if stage is None else message}")
    if stage is not None:
        return 1
    cases = [("static", name, change, GOOD) for name, change in STATIC.items()]
    cases += [("runtime", name, None, GOOD | change) for name, change in RUNTIME.items()]
    missed = []
    for expected, name, change, parameters in cases:
        stage, message = attempt(change, parameters)
        if stage != expected:
            missed.append(name)
            message = f"NOT DETECTED {message}"
        print(f"[validation] {expected} {name}: {message}", flush=True)
    print(f"[check] inserted mistakes detected: {len(cases) - len(missed)}/{len(cases)}; missed: {missed or 'none'}")
    if os.environ.get("STRICT") == "1":
        return 1 if missed else 0
    return 1 if set(missed) - KNOWN_MISSES else 0


if __name__ == "__main__":
    sys.exit(main())
