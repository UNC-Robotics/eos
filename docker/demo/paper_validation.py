"""Static and runtime validation of EOS 0.7.2 (section III-A of the paper).

Puts one mistake at a time into a copy of the authors' color_lab package and checks that EOS refuses
to load it (static) or refuses the task (runtime). The untouched package must load.
"""

import logging
import shutil
import sys
import tempfile
from pathlib import Path

from eos.configuration.configuration_manager import ConfigurationManager
from eos.configuration.entities.task import TaskConfig
from eos.logging.batch_error_logger import raise_batched_errors
from eos.tasks.exceptions import EosTaskValidationError
from eos.tasks.validation.task_validator import TaskValidator

LAB = "labs/color_lab/lab.yml"
EXPERIMENT = "experiments/color_mixing/template_experiment.yml"
MIX = "tasks/color_mixing/task.yml"

# Each entry has a name, the file, the text to change and its replacement
STATIC = {
    "missing task parameter": (EXPERIMENT, "      black_volume: eos_dynamic\n", ""),
    "numeric parameter without unit": (MIX, "    type: int\n    unit: sec\n", "    type: int\n"),
    "device on a computer that is not in the lab": (
        LAB,
        "    computer: eos_computer\n",
        "    computer: missing_computer\n",
    ),
    "duplicate container ID": (LAB, "      - c_b\n", "      - c_a\n"),
    "device in an unknown location": (LAB, "    location: cleaning_station\n", "    location: nowhere\n"),
    "unknown device type": (LAB, "    type: color_mixer\n", "    type: color_mixr\n"),
    "reference to a missing output": (EXPERIMENT, "red: analyze_color.red", "red: analyze_color.rde"),
    "reference with the wrong data type": (EXPERIMENT, "red: analyze_color.red", "red: mix_colors.total_color_volume"),
    "container that is not in the lab": (EXPERIMENT, "beaker: {{ container }}", "beaker: c_z"),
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


def load(root: Path, change: tuple[str, str, str] | None = None) -> ConfigurationManager:
    user_dir = Path(tempfile.mkdtemp()) / "user"
    shutil.copytree(root / "user" / "color_lab", user_dir / "color_lab")
    if change:
        file, old, new = change
        path = user_dir / "color_lab" / file
        text = path.read_text()
        if old not in text:
            raise ValueError(f"text to change not found in {file}")
        path.write_text(text.replace(old, new, 1))
    manager = ConfigurationManager(str(user_dir))
    manager.load_labs({"color_lab"})
    manager.load_experiments({"color_mixing_1", "color_mixing_2", "color_mixing_3"})
    return manager


def mix_task(parameters: dict) -> TaskConfig:
    return TaskConfig(
        id="mix",
        type="Mix Colors",
        devices=[{"lab_id": "color_lab", "id": "color_mixer_1"}],
        containers={"beaker": "c_a"},
        parameters=parameters,
    )


def first_line(error: BaseException) -> str:
    return " ".join(str(error).split())[:170]


def pending_errors() -> str:
    """EOS 0.7.2 collects messages in one global list; a crash in between leaves them for the next check."""
    try:
        raise_batched_errors(EosTaskValidationError)
    except EosTaskValidationError as error:
        return f" (message left behind: {first_line(error)})"
    return ""


def main() -> int:
    logging.disable(logging.CRITICAL)
    root = Path(sys.argv[1])
    sys.path.insert(0, str(root))  # the package imports itself as user.color_lab
    manager = load(root)
    print("[validation] untouched color_lab package: loads")
    found = 0
    for name, change in STATIC.items():
        try:
            load(root, change)
            print(f"[validation] static  {name}: NOT DETECTED")
        except ValueError as error:
            if "text to change" in str(error):
                raise
            found += 1
            print(
                f"[validation] static  {name}: detected, {type(error).__name__}: {first_line(error)}{pending_errors()}"
            )
        except Exception as error:  # EOS raises several exception types
            found += 1
            print(
                f"[validation] static  {name}: detected, {type(error).__name__}: {first_line(error)}{pending_errors()}"
            )

    validator = TaskValidator(manager)
    validator.validate(mix_task(dict(GOOD)))
    print("[validation] correct Mix Colors task: accepted")
    for name, change in RUNTIME.items():
        try:
            validator.validate(mix_task(GOOD | change))
            print(f"[validation] runtime {name}: NOT DETECTED")
        except Exception as error:  # EOS raises several exception types
            found += 1
            print(f"[validation] runtime {name}: detected, {type(error).__name__}: {first_line(error)}")
    total = len(STATIC) + len(RUNTIME)
    print(f"[validation] {found}/{total} mistakes detected")
    return 0 if found == total else 1


if __name__ == "__main__":
    sys.exit(main())
