# © 2025 ETH Zurich, Robotic Systems Lab
# Author: Filip Bjelonic
# Licensed under the Apache License 2.0

"""Pool identified joint parameters across robot instances, grouped by joint suffix."""

from __future__ import annotations

import argparse
import csv
import io
import math
import os
import pickle
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import torch

_DEFAULT_TASK = "Isaac-Pace-Anymal-D-v0"
_DEFAULT_GROUPS = ("HAA", "HFE", "KFE", "WHEEL")
_PATTERN = "best_result_*.pt"
_VARIANCE_DEFINITION = "population (divide by N)"


def _load_parameters(path: Path) -> dict[str, float]:
    """Read only the parameter contract; do not retain trajectories or validate their fit."""
    try:
        result = torch.load(path, map_location="cpu", weights_only=True)
    except RuntimeError as exc:
        if isinstance(exc, torch.OutOfMemoryError) or any(
            message in str(exc).lower() for message in ("out of memory", "allocate memory")
        ):
            raise
        raise ValueError(f"{path}: cannot load result: {exc}") from exc
    except (
        pickle.UnpicklingError,
        EOFError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        ImportError,
    ) as exc:
        raise ValueError(f"{path}: cannot load result: {exc}") from exc

    if not isinstance(result, dict):
        raise ValueError(f"{path}: result must be a dictionary")
    version = result.get("schema_version")
    if type(version) is not int or version not in (2, 3):
        raise ValueError(f"{path}: schema_version must be 2 or 3")
    names, params = result.get("parameter_names"), result.get("params")
    if not isinstance(names, (list, tuple)) or not names or any(not isinstance(n, str) or not n for n in names):
        raise ValueError(f"{path}: parameter_names must be a nonempty sequence of nonempty strings")
    if len(set(names)) != len(names):
        raise ValueError(f"{path}: duplicate parameter_names")
    for name in names:
        if name == "delay":
            continue
        kind, separator, joint = name.partition(":")
        if not separator or not kind or not joint or ":" in joint:
            raise ValueError(f"{path}: invalid parameter name {name!r}; expected parameter:joint or delay")
    if not isinstance(params, torch.Tensor) or params.shape != (len(names),) or not params.is_floating_point():
        raise ValueError(f"{path}: params must be a floating tensor with shape ({len(names)},)")
    if not torch.isfinite(params).all():
        raise ValueError(f"{path}: nonfinite params")
    return dict(zip(names, params.tolist(), strict=True))


def compute_statistics(paths: Sequence[Path], joint_groups: Sequence[str]) -> dict[str, Any]:
    """Return pooled population statistics for matching joints from every input file.

    All files must contain the same selected parameter names, in any order.
    Values keep their stored units and signs; variance has squared units.
    This CPU-only function neither prints nor writes files.
    """
    if not paths:
        raise ValueError("At least one result file is required")
    resolved_paths = [path.resolve() for path in paths]
    if len(set(resolved_paths)) != len(resolved_paths):
        raise ValueError("Duplicate result file paths")
    if not joint_groups or any(not isinstance(group, str) or not group for group in joint_groups):
        raise ValueError("joint_groups must contain nonempty suffix strings")
    groups = list(dict.fromkeys(joint_groups))
    pooled: dict[str, dict[str, list[float]]] = {group: {} for group in groups}
    expected_names: set[str] | None = None
    shared: set[str] = set()
    for path in paths:
        parameters = _load_parameters(path)
        selected = {
            name
            for name in parameters
            if name != "delay" and any(name.partition(":")[2].endswith(group) for group in groups)
        }
        if not selected:
            raise ValueError(f"{path}: no joint parameters match suffixes {groups}")
        if expected_names is not None and selected != expected_names:
            raise ValueError(
                f"{path}: selected parameter names differ from {paths[0]}; "
                f"missing={sorted(expected_names - selected)}, added={sorted(selected - expected_names)}"
            )
        expected_names = selected
        if "delay" in parameters:
            shared.add("delay")
        for name, value in parameters.items():
            if name not in selected:
                continue
            kind, joint = name.split(":")
            for group in groups:
                if joint.endswith(group):
                    pooled[group].setdefault(kind, []).append(value)
    missing_groups = [group for group in groups if not pooled[group]]
    if missing_groups:
        raise ValueError(f"No joint parameters match suffixes {missing_groups}")

    statistics: dict[str, dict[str, dict[str, int | float]]] = {}
    for group, grouped_values in pooled.items():
        statistics[group] = {}
        for kind, values in sorted(grouped_values.items()):
            tensor = torch.tensor(values, dtype=torch.float64, device="cpu")
            variance, mean = torch.var_mean(tensor, correction=0)
            row = {
                "mean": mean.item(),
                "variance": variance.item(),
                "max": tensor.max().item(),
                "min": tensor.min().item(),
            }
            if not all(math.isfinite(value) for value in row.values()):
                raise ValueError(f"Nonfinite statistics for {group}/{kind}")
            statistics[group][kind] = {"count": len(values), **row}
    return {
        "files": [str(path) for path in paths],
        "statistics": statistics,
        "skipped_shared_parameters": sorted(shared),
    }


def _result_files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.glob(_PATTERN) if path.is_file())


def _resolve_run(root: Path, task: str, folder_name: str | None) -> tuple[Path, list[Path]]:
    task = task.split(":")[-1]
    if not task or task in (".", "..") or "/" in task or "\\" in task:
        raise ValueError("task must contain a nonempty task directory name")
    if folder_name is not None and (
        not folder_name or Path(folder_name).is_absolute() or ".." in Path(folder_name).parts
    ):
        raise ValueError("folder_name must be a nonempty relative path without '..'")
    roots = (root / "logs" / "pace-sim2real" / task, root / "logs" / "pace" / task)
    for run_root in roots:
        if folder_name is not None:
            folder = run_root / folder_name
            files = _result_files(folder)
            if files:
                return folder, files
        elif run_root.is_dir():
            candidates = [folder for folder in run_root.iterdir() if folder.is_dir() and _result_files(folder)]
            if candidates:
                folder = max(candidates, key=lambda item: (item.stat().st_mtime_ns, item.name))
                return folder, _result_files(folder)
    searched = ", ".join(str(path / folder_name if folder_name is not None else path) for path in roots)
    raise FileNotFoundError(f"No files matching {_PATTERN} under {searched}")


def _validate_output_path(output: str | Path) -> Path:
    if isinstance(output, str):
        if not output or output.endswith(("/", "\\")):
            raise ValueError(f"Output path must be a .csv file path: {output!r}")
        path = Path(output)
    else:
        path = output
    path = path.expanduser()
    if path.suffix.lower() != ".csv" or path.name.lower() == ".csv":
        raise ValueError(f"Output path must end with .csv: {path}")
    if os.path.lexists(path):
        raise FileExistsError(f"Output file already exists: {path}")
    return path


def write_statistics_csv(output_path: Path, run_folder: Path, report: dict[str, Any]) -> Path:
    """Write pooled statistics and run metadata to a new Excel-friendly UTF-8 BOM CSV file."""
    path = _validate_output_path(output_path)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, dialect="excel")
    writer.writerow(["run", str(run_folder)])
    writer.writerow(["file_count", len(report["files"])])
    writer.writerow(["files", ", ".join(Path(file_path).name for file_path in report["files"])])
    writer.writerow(["variance_definition", _VARIANCE_DEFINITION])
    writer.writerow(["skipped_shared_parameters", ", ".join(report["skipped_shared_parameters"])])
    writer.writerow([])
    writer.writerow(["group", "parameter", "count", "mean", "variance", "max", "min"])
    for group, parameters in report["statistics"].items():
        for kind, row in parameters.items():
            writer.writerow([group, kind, row["count"], row["mean"], row["variance"], row["max"], row["min"]])
    content = buffer.getvalue()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Open exclusively before the cleanup block so an existing or racing file can never be unlinked.
    stream = path.open("x", encoding="utf-8-sig", newline="")
    try:
        with stream:
            stream.write(content)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", default=_DEFAULT_TASK, help="Task ID (namespace prefixes allowed).")
    parser.add_argument("--folder_name", help="Task-relative directory; otherwise select the latest matching run.")
    parser.add_argument(
        "--joint_groups",
        nargs="+",
        default=list(_DEFAULT_GROUPS),
        help="Case-sensitive joint suffixes (default: %(default)s).",
    )
    parser.add_argument("--output", help="Write statistics and metadata to a new .csv file.")
    args = parser.parse_args(argv)
    root = Path(os.environ.get("PACE_ROOT", Path(__file__).resolve().parents[2])).expanduser()
    output_path: Path | None = None
    try:
        if args.output is not None:
            output_path = _validate_output_path(args.output)
        folder, paths = _resolve_run(root, args.task, args.folder_name)
        report = compute_statistics(paths, args.joint_groups)
        if output_path is not None:
            output_path = write_statistics_csv(output_path, folder, report)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    if output_path is not None:
        print(f"Saved CSV: {output_path}")
        return 0

    print(f"Run: {folder}")
    print(f"Files ({len(paths)}): {', '.join(path.name for path in paths)}")
    print(f"Variance: {_VARIANCE_DEFINITION}")
    if report["skipped_shared_parameters"]:
        print("Skipped shared parameters: " + ", ".join(report["skipped_shared_parameters"]))
    print("group parameter count mean variance max min")
    for group, parameters in report["statistics"].items():
        for kind, row in parameters.items():
            values = " ".join(f"{row[key]:.10g}" for key in ("mean", "variance", "max", "min"))
            print(f"{group} {kind} {row['count']} {values}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
