#!/usr/bin/env python3
"""Manual check for dev_plan steps 1-2: start and stop the Chandra and olmOCR vLLMs.

Run on the host (not in the dev container), as your normal user, from the repo root:

    python3 check_vllm_start_stop.py

Sequence, for each model (Chandra, then olmOCR):
  1. OCROrchestrator(mode).turn_on_vllms()
  2. docker ps: the model's container is running, the other model's is not
  3. OCROrchestrator(mode).turn_off_vllms()
  4. docker ps: the model's container is gone

Containers are matched by a substring of `docker ps` name/image (default: the model
name). Override with --chandra-match / --olmocr-match if your container names differ.
Both services are stopped on exit, including after a failure or Ctrl+C.
Exit code 0 if every check passed, 1 otherwise.
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path
from typing import Literal, cast

# Find the repo's src/ by walking up from this file, so the script works wherever it
# sits in the repo (root or vllm_reference/) without installing the package.
_here = Path(__file__).resolve()
_src = next(
    (p / "src" for p in _here.parents if (p / "src" / "ocr_pipeline").is_dir()), None
)
if _src is None:
    sys.exit(f"Cannot find src/ocr_pipeline above {_here}")
sys.path.insert(0, str(_src))
from ocr_pipeline.ocr_controllers import OCROrchestrator

Mode = Literal["chandra", "olmocr"]
_MODES: tuple[Mode, Mode] = ("chandra", "olmocr")


def _docker_ps() -> list[str]:
    """Return one 'name  image  status' line per running container."""
    result = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"docker ps failed: {result.stderr.strip()} "
            "(is your user in the docker group?)"
        )
    return [line for line in result.stdout.splitlines() if line.strip()]


def _matching(match: str) -> list[str]:
    return [line for line in _docker_ps() if match.lower() in line.lower()]


def _expect(label: str, match: str, running: bool, wait: float) -> bool:
    """Poll docker ps until a container matching `match` is (not) running."""
    deadline = time.monotonic() + wait
    while True:
        found = _matching(match)
        if bool(found) == running:
            print(f"  PASS  {label}")
            for line in found:
                print(f"        {line}")
            return True
        if time.monotonic() >= deadline:
            print(f"  FAIL  {label} (after {wait:.0f} s)")
            for line in found:
                print(f"        {line}")
            return False
        time.sleep(2)


def _stop_quietly(mode: Mode) -> None:
    try:
        OCROrchestrator(Path.cwd(), mode).turn_off_vllms()
    except Exception as exc:  # noqa: BLE001 - best-effort cleanup
        print(f"  WARNING: could not stop {mode}: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chandra-match", default="chandra")
    parser.add_argument("--olmocr-match", default="olmocr")
    parser.add_argument(
        "--only", choices=_MODES, help="check one model instead of both"
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=60,
        help="seconds to wait for docker ps to reflect a start/stop (default 60)",
    )
    args = parser.parse_args(argv)
    matches = {"chandra": args.chandra_match, "olmocr": args.olmocr_match}
    modes: list[Mode] = [cast(Mode, args.only)] if args.only else list(_MODES)

    print("docker ps before the check:")
    for line in _docker_ps() or ["(no running containers)"]:
        print(f"  {line}")

    results: list[bool] = []
    completed = False
    try:
        for mode in modes:
            other: Mode = "olmocr" if mode == "chandra" else "chandra"
            orch = OCROrchestrator(Path.cwd(), mode)
            print(f"\n=== {mode}: start ===")
            try:
                orch.turn_on_vllms()
            except RuntimeError as exc:
                print(f"  FAIL  turn_on_vllms: {exc}")
                results.append(False)
                _stop_quietly(mode)
                continue
            results.append(
                _expect(f"{mode} container running", matches[mode], True, args.wait)
            )
            results.append(
                _expect(f"{other} container not running", matches[other], False, 0)
            )

            print(f"\n=== {mode}: stop ===")
            try:
                orch.turn_off_vllms()
            except RuntimeError as exc:
                print(f"  FAIL  turn_off_vllms: {exc}")
                results.append(False)
                continue
            results.append(
                _expect(f"{mode} container gone", matches[mode], False, args.wait)
            )
        completed = True
    finally:
        # Also runs on Ctrl+C or an unexpected error, so the GPU is never left occupied.
        if not completed or not all(results):
            print("\nCleanup: making sure both services are stopped...")
            for mode in _MODES:
                _stop_quietly(mode)

    passed = sum(results)
    print(f"\nResult: {passed}/{len(results)} checks passed.")
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
