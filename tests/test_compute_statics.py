# SPDX-License-Identifier: Apache-2.0
"""CPU contract tests for pooled identification parameter statistics."""

import csv
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
import torch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/pace/compute_statics.py"
TASK = "Isaac-Test-v0"


@pytest.fixture(scope="module")
def stats():
    spec = importlib.util.spec_from_file_location("compute_statics_tests", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save_result(path, names=("armature:LF_HAA", "armature:RF_HAA"), values=(1.0, 3.0), version=2):
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"schema_version": version, "parameter_names": names, "params": torch.tensor(values, dtype=torch.float32)}, path
    )
    return path


def test_pool_all_instances_and_joints_despite_different_orders(stats, tmp_path):
    first = save_result(tmp_path / "one.pt")
    second = save_result(tmp_path / "two.pt", ("armature:RF_HAA", "armature:LF_HAA"), (7.0, 5.0), version=3)
    report = stats.compute_statistics([first, second], ["HAA"])
    assert report["files"] == [str(first), str(second)]
    assert report["skipped_shared_parameters"] == []
    assert list(report["statistics"]) == ["HAA"]
    assert list(report["statistics"]["HAA"]) == ["armature"]
    assert report["statistics"]["HAA"]["armature"] == pytest.approx(
        {"count": 4, "mean": 4.0, "variance": 5.0, "max": 7.0, "min": 1.0}, rel=1e-12, abs=1e-12
    )


def test_parameters_suffixes_shared_delay_and_singletons(stats, tmp_path):
    path = save_result(
        tmp_path / "result.pt",
        ("friction_ratio:LF_WHEEL", "encoder_bias:LF_HAA", "armature:LF_WHEEL", "delay", "armature:LF_HAA"),
        (0.5, -0.25, 4.0, 10.0, 2.0),
    )
    report = stats.compute_statistics([path], ["WHEEL", "HAA", "WHEEL", "AA"])
    assert list(report["statistics"]) == ["WHEEL", "HAA", "AA"]
    assert list(report["statistics"]["WHEEL"]) == ["armature", "friction_ratio"]
    assert list(report["statistics"]["HAA"]) == ["armature", "encoder_bias"]
    assert report["statistics"]["HAA"] == report["statistics"]["AA"]
    assert report["statistics"]["HAA"]["encoder_bias"]["mean"] == -0.25
    assert report["skipped_shared_parameters"] == ["delay"]
    for group in report["statistics"].values():
        for row in group.values():
            assert row["count"] == 1
            assert row["variance"] == 0.0
    for suffix in ("haa", "armature"):
        with pytest.raises(ValueError, match=suffix):
            stats.compute_statistics([path], [suffix])


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("schema_version", 1, "schema_version"),
        ("schema_version", True, "schema_version"),
        ("schema_version", 2.0, "schema_version"),
        ("parameter_names", [], "parameter_names"),
        ("parameter_names", "armature:LF_HAA", "parameter_names"),
        ("parameter_names", [3], "parameter_names"),
        ("parameter_names", [""], "parameter_names"),
        ("parameter_names", ["armature:LF_HAA", "armature:LF_HAA"], "duplicate"),
        ("parameter_names", ["unknown"], "invalid parameter"),
        ("parameter_names", [":LF_HAA"], "invalid parameter"),
        ("parameter_names", ["armature:"], "invalid parameter"),
        ("parameter_names", ["armature:LF:HAA"], "invalid parameter"),
        ("params", torch.tensor([1.0]), "shape"),
        ("params", torch.tensor([[1.0, 3.0]]), "shape"),
        ("params", torch.tensor([1, 3]), "floating tensor"),
        ("params", [1.0, 3.0], "floating tensor"),
        ("params", torch.tensor([1.0, float("nan")]), "nonfinite"),
        ("params", torch.tensor([float("inf"), 3.0]), "nonfinite"),
    ],
)
def test_invalid_record_fields_have_file_context(stats, tmp_path, field, value, message):
    record = {
        "schema_version": 2,
        "parameter_names": ["armature:LF_HAA", "armature:RF_HAA"],
        "params": torch.tensor([1.0, 3.0]),
        field: value,
    }
    path = tmp_path / "invalid.pt"
    torch.save(record, path)
    with pytest.raises(ValueError, match=message) as error:
        stats.compute_statistics([path], ["HAA"])
    assert path.name in str(error.value)


@pytest.mark.parametrize("contents", [b"corrupt file", b"", b"PK\x03\x04broken archive"])
def test_corrupt_files_have_context(stats, tmp_path, contents):
    path = tmp_path / "broken.pt"
    path.write_bytes(contents)
    with pytest.raises(ValueError, match="broken.pt"):
        stats.compute_statistics([path], ["HAA"])


def test_non_dict_and_missing_fields(stats, tmp_path):
    path = tmp_path / "invalid.pt"
    for record, message in [(torch.tensor([1.0]), "dictionary"), ({"schema_version": 2}, "parameter_names")]:
        torch.save(record, path)
        with pytest.raises(ValueError, match=message):
            stats.compute_statistics([path], ["HAA"])


def test_missing_file_and_invalid_selections(stats, tmp_path):
    with pytest.raises(OSError, match="missing.pt"):
        stats.compute_statistics([tmp_path / "missing.pt"], ["HAA"])
    with pytest.raises(ValueError, match="At least one"):
        stats.compute_statistics([], ["HAA"])
    path = save_result(tmp_path / "result.pt")
    with pytest.raises(ValueError, match="Duplicate"):
        stats.compute_statistics([path, path], ["HAA"])
    for groups in ([], [""], [None]):
        with pytest.raises(ValueError, match="suffix"):
            stats.compute_statistics([path], groups)
    with pytest.raises(ValueError, match="WHEEL"):
        stats.compute_statistics([path], ["HAA", "WHEEL"])


def test_selected_sets_must_match_but_unselected_sets_may_differ(stats, tmp_path):
    first = save_result(tmp_path / "one.pt", ("armature:LF_HAA", "armature:LF_WHEEL"), (1.0, 9.0))
    second = save_result(tmp_path / "two.pt", ("armature:LF_HAA",), (3.0,))
    assert stats.compute_statistics([first, second], ["HAA"])["statistics"]["HAA"]["armature"]["count"] == 2
    with pytest.raises(ValueError, match="missing=.*armature:LF_WHEEL") as error:
        stats.compute_statistics([first, second], ["HAA", "WHEEL"])
    assert "two.pt" in str(error.value)
    with pytest.raises(ValueError, match="added=.*armature:LF_WHEEL"):
        stats.compute_statistics([second, first], ["HAA", "WHEEL"])
    save_result(second, ("armature:LF_HAA", "friction_ratio:LF_HAA"), (1.0, 0.5))
    with pytest.raises(ValueError, match="friction_ratio:LF_HAA"):
        stats.compute_statistics([first, second], ["HAA"])
    save_result(second, ("armature:LF_HAA", "armature:LF_WHEEL"), (1.0, float("nan")))
    with pytest.raises(ValueError, match="nonfinite"):
        stats.compute_statistics([second], ["HAA"])


def test_float64_reduction_and_overflow(stats, tmp_path):
    path = tmp_path / "result.pt"
    record = {
        "schema_version": 2,
        "parameter_names": ["armature:LF_HAA", "armature:RF_HAA"],
        "params": torch.tensor([100_000_000.0, 100_000_008.0], dtype=torch.float32),
    }
    torch.save(record, path)
    row = stats.compute_statistics([path], ["HAA"])["statistics"]["HAA"]["armature"]
    assert row["mean"] == 100_000_004.0
    assert row["variance"] == 16.0
    record["params"] = torch.tensor([-1e308, 1e308], dtype=torch.float64)
    torch.save(record, path)
    with pytest.raises(ValueError, match="Nonfinite statistics.*HAA/armature"):
        stats.compute_statistics([path], ["HAA"])


@pytest.mark.parametrize("error", [MemoryError("memory"), RuntimeError("cannot allocate memory"), KeyboardInterrupt()])
def test_resource_and_interrupt_errors_propagate(stats, tmp_path, monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(stats.torch, "load", fail)
    with pytest.raises(type(error)):
        stats.compute_statistics([tmp_path / "one.pt"], ["HAA"])


def test_cli_filters_files_and_prints_complete_report(stats, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "logs/pace-sim2real" / TASK / "best_results"
    save_result(folder / "best_result_b.pt", ("armature:LF_HAA", "delay"), (3.0, 4.0))
    save_result(folder / "best_result_a.pt", ("delay", "armature:LF_HAA"), (5.0, 1.0))
    (folder / "best_result.pt").write_text("ignored")
    (folder / "notes.txt").write_text("ignored")
    (folder / "best_result_directory.pt").mkdir()
    save_result(folder / "nested/best_result_extra.pt")
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    assert stats.main(["--task", "namespace:" + TASK, "--folder_name", "best_results", "--joint_groups", "HAA"]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert "Files (2): best_result_a.pt, best_result_b.pt" in output.out
    assert "Variance: population (divide by N)" in output.out
    assert "Skipped shared parameters: delay" in output.out
    assert output.out.splitlines()[-2:] == ["group parameter count mean variance max min", "HAA armature 2 2 1 3 1"]


def test_root_precedence_and_latest_matching_run(stats, tmp_path, monkeypatch, capsys):
    current = tmp_path / "logs/pace-sim2real" / TASK
    legacy = tmp_path / "logs/pace" / TASK
    save_result(legacy / "legacy/best_result_1.pt")
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    args = ["--task", TASK, "--joint_groups", "HAA"]
    assert stats.main(args) == 0
    assert str(legacy / "legacy") in capsys.readouterr().out
    for name in ("run_a", "run_b"):
        save_result(current / name / "best_result_1.pt")
        os.utime(current / name, ns=(1_000_000_000, 1_000_000_000))
    save_result(current / "incomplete/best_result.pt")
    assert stats.main(args) == 0
    assert str(current / "run_b") in capsys.readouterr().out
    os.utime(current / "run_a", ns=(2_000_000_000, 2_000_000_000))
    assert stats.main(args) == 0
    assert str(current / "run_a") in capsys.readouterr().out
    assert stats.main([*args, "--folder_name", "legacy"]) == 0
    assert str(legacy / "legacy") in capsys.readouterr().out
    save_result(current / "legacy/best_result_1.pt")
    assert stats.main([*args, "--folder_name", "legacy"]) == 0
    assert str(current / "legacy") in capsys.readouterr().out


def test_selected_invalid_directory_does_not_fall_back(stats, tmp_path, monkeypatch, capsys):
    for root in ("pace-sim2real", "pace"):
        save_result(tmp_path / "logs" / root / TASK / "best_results/best_result_1.pt")
    bad_path = tmp_path / "logs/pace-sim2real" / TASK / "best_results/best_result_2.pt"
    bad_path.write_bytes(b"invalid")
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    with pytest.raises(SystemExit) as error:
        stats.main(["--task", TASK, "--folder_name", "best_results", "--joint_groups", "HAA"])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert bad_path.name in output.err


@pytest.mark.parametrize(
    "selection",
    [
        ["--task", ""],
        ["--task", "ns:"],
        ["--task", "../task"],
        ["--task", ".."],
        ["--task", "a\\b"],
        ["--folder_name", ""],
        ["--folder_name", "/absolute"],
        ["--folder_name", "nested/../run"],
        ["--folder_name", "missing"],
    ],
)
def test_cli_invalid_selection_returns_two_without_table(stats, tmp_path, monkeypatch, capsys, selection):
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    with pytest.raises(SystemExit) as error:
        stats.main(selection)
    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "error:" in output.err


def test_expanduser_and_default_task_and_groups(stats, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "logs/pace-sim2real/Isaac-Pace-Anymal-D-v0/run"
    save_result(
        folder / "best_result_1.pt", tuple(f"armature:LF_{g}" for g in ("HAA", "HFE", "KFE", "WHEEL")), (1, 2, 3, 4)
    )
    # Use the existing home; do not repurpose HOME for a test fixture.
    relative = os.path.relpath(tmp_path, Path.home())
    monkeypatch.setenv("PACE_ROOT", "~/" + relative)
    assert stats.main([]) == 0
    output = capsys.readouterr().out
    assert [line.split()[0] for line in output.splitlines()[-4:]] == ["HAA", "HFE", "KFE", "WHEEL"]


def test_cli_subprocess_success_failure_and_help(tmp_path):
    folder = tmp_path / "logs/pace-sim2real" / TASK / "best_results"
    save_result(folder / "best_result_1.pt")
    env = {**os.environ, "PACE_ROOT": str(tmp_path), "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    base = [sys.executable, str(SCRIPT)]
    args = ["--task", TASK, "--folder_name", "best_results", "--joint_groups", "HAA"]
    success = subprocess.run([*base, *args], env=env, capture_output=True, text=True, timeout=30)
    assert success.returncode == 0, success.stderr
    assert "HAA armature 2 2 1 3 1" in success.stdout
    failure = subprocess.run([*base, *args, "WHEEL"], env=env, capture_output=True, text=True, timeout=30)
    assert failure.returncode == 2
    assert "WHEEL" in failure.stderr
    assert failure.stdout == ""
    help_result = subprocess.run([*base, "--help"], env=env, capture_output=True, text=True, timeout=30)
    assert help_result.returncode == 0
    assert "--joint_groups" in help_result.stdout
    assert "--output" in help_result.stdout


def test_cli_output_csv_format_precision_metadata_and_parent_creation(stats, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "logs/pace-sim2real" / TASK / "测试目录"
    save_result(folder / "best_result_b.pt", ("armature:LF_HAA", "armature:RF_HAA", "delay"), (1.0, 2.0, 4.0))
    save_result(folder / "best_result_a.pt", ("delay", "armature:LF_HAA", "armature:RF_HAA"), (5.0, 1.0, 1.0))
    # Values for HAA armature: [1.0, 1.0, 1.0, 2.0] -> mean=1.25; test non-terminating float64 with 3 values:
    save_result(folder / "best_result_c.pt", ("armature:LF_HAA", "armature:RF_HAA", "delay"), (1.0, 1.0, 6.0))
    # Pooled HAA armature across 3 files: [1, 1, 1, 2, 1, 1] -> N=6, mean=7/6, var=5/36 (both >10 significant digits)
    output_csv = tmp_path / "导出目录" / "nested" / "stats.CSV"
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))

    rc = stats.main(["--task", TASK, "--folder_name", "测试目录", "--joint_groups", "HAA", "--output", str(output_csv)])
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == f"Saved CSV: {output_csv}\n"

    raw = output_csv.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in raw and b"\r\r\n" not in raw

    with output_csv.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    expected_report = stats.compute_statistics(
        [folder / "best_result_a.pt", folder / "best_result_b.pt", folder / "best_result_c.pt"], ["HAA"]
    )
    expected_row = expected_report["statistics"]["HAA"]["armature"]
    assert rows[:7] == [
        ["run", str(folder)],
        ["file_count", "3"],
        ["files", "best_result_a.pt, best_result_b.pt, best_result_c.pt"],
        ["variance_definition", "population (divide by N)"],
        ["skipped_shared_parameters", "delay"],
        [],
        ["group", "parameter", "count", "mean", "variance", "max", "min"],
    ]
    assert len(rows) == 8
    data_row = rows[7]
    assert data_row[:3] == ["HAA", "armature", "6"]
    assert data_row[3] == str(expected_row["mean"])
    assert data_row[4] == str(expected_row["variance"])
    assert len(data_row[3]) > 12  # Full float64 precision, not truncated to .10g
    assert float(data_row[3]) == pytest.approx(7.0 / 6.0, rel=1e-15, abs=1e-15)
    assert float(data_row[4]) == pytest.approx(5.0 / 36.0, rel=1e-15, abs=1e-15)
    assert float(data_row[5]) == 2.0
    assert float(data_row[6]) == 1.0


def test_write_statistics_csv_without_skipped_shared_and_expanduser(stats, tmp_path):
    first = save_result(tmp_path / "run" / "best_result_1.pt", ("armature:LF_HAA", "friction:LF_WHEEL"), (2.0, 0.5))
    report = stats.compute_statistics([first], ["WHEEL", "HAA"])
    relative_home = os.path.relpath(tmp_path / "sub" / "out.csv", Path.home())
    tilde_path = Path("~/" + relative_home)

    written = stats.write_statistics_csv(tilde_path, first.parent, report)
    assert written.resolve() == (tmp_path / "sub" / "out.csv").resolve()
    with written.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[4] == ["skipped_shared_parameters", ""]
    assert rows[5] == []
    assert rows[6] == ["group", "parameter", "count", "mean", "variance", "max", "min"]
    assert [row[:2] for row in rows[7:]] == [["WHEEL", "friction"], ["HAA", "armature"]]


@pytest.mark.parametrize(
    "bad_output",
    ["", "out.csv/", "out.csv\\", "out.txt", "out.pt", ".csv", "sub/.csv", ".CSV"],
)
def test_cli_output_invalid_path_rejected_without_writing(stats, tmp_path, monkeypatch, capsys, bad_output):
    folder = tmp_path / "logs/pace-sim2real" / TASK / "run"
    save_result(folder / "best_result_1.pt")
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        stats.main(["--task", TASK, "--folder_name", "run", "--joint_groups", "HAA", "--output", bad_output])
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error:" in captured.err
    assert not (tmp_path / "sub").exists()


def test_cli_output_existing_file_dir_symlink_and_blocked_parent_refused(stats, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "logs/pace-sim2real" / TASK / "run"
    save_result(folder / "best_result_1.pt")
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    base_args = ["--task", TASK, "--folder_name", "run", "--joint_groups", "HAA"]

    existing_file = tmp_path / "existing.csv"
    existing_file.write_bytes(b"keep-me")
    existing_dir = tmp_path / "existing_dir.csv"
    existing_dir.mkdir()
    target_file = tmp_path / "real_target.csv"
    target_file.write_bytes(b"target-bytes")
    live_symlink = tmp_path / "live_link.csv"
    live_symlink.symlink_to(target_file)
    broken_target = tmp_path / "never_created.csv"
    broken_symlink = tmp_path / "broken_link.csv"
    broken_symlink.symlink_to(broken_target)
    blocker_file = tmp_path / "blocker"
    blocker_file.write_bytes(b"not-a-dir")
    blocked_output = blocker_file / "out.csv"

    for candidate in (existing_file, existing_dir, live_symlink, broken_symlink, blocked_output):
        with pytest.raises(SystemExit) as error:
            stats.main([*base_args, "--output", str(candidate)])
        assert error.value.code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "error:" in captured.err

    assert existing_file.read_bytes() == b"keep-me"
    assert existing_dir.is_dir()
    assert target_file.read_bytes() == b"target-bytes"
    assert broken_symlink.is_symlink()
    assert not broken_target.exists()
    assert blocker_file.read_bytes() == b"not-a-dir"


def test_cli_output_input_failure_does_not_create_parent_or_csv(stats, tmp_path, monkeypatch, capsys):
    missing_parent = tmp_path / "should_not_exist"
    output_csv = missing_parent / "nested" / "stats.csv"
    monkeypatch.setenv("PACE_ROOT", str(tmp_path))
    with pytest.raises(SystemExit) as error:
        stats.main(["--task", TASK, "--folder_name", "missing", "--joint_groups", "HAA", "--output", str(output_csv)])
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error:" in captured.err
    assert not missing_parent.exists()


def test_write_statistics_csv_cleans_up_partial_file_on_write_error(stats, tmp_path, monkeypatch):
    src = save_result(tmp_path / "run" / "best_result_1.pt")
    report = stats.compute_statistics([src], ["HAA"])
    output_csv = tmp_path / "out" / "partial.csv"
    original_open = Path.open

    class FailingStream:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, exc_type, exc, tb):
            return self._inner.__exit__(exc_type, exc, tb)

        def write(self, data):
            self._inner.write(data[:10])
            raise OSError("disk full")

    def failing_open(self, mode="r", *args, **kwargs):
        handle = original_open(self, mode, *args, **kwargs)
        if self == output_csv and "x" in mode:
            return FailingStream(handle)
        return handle

    monkeypatch.setattr(Path, "open", failing_open)
    with pytest.raises(OSError, match="disk full"):
        stats.write_statistics_csv(output_csv, src.parent, report)
    assert not output_csv.exists()


def test_cli_subprocess_output_csv_success_and_no_overwrite(tmp_path):
    folder = tmp_path / "logs/pace-sim2real" / TASK / "best_results"
    save_result(folder / "best_result_1.pt")
    csv_path = tmp_path / "exports" / "nested" / "summary.csv"
    env = {**os.environ, "PACE_ROOT": str(tmp_path), "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    cmd = [
        sys.executable,
        str(SCRIPT),
        "--task",
        TASK,
        "--folder_name",
        "best_results",
        "--joint_groups",
        "HAA",
        "--output",
        str(csv_path),
    ]

    first = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
    assert first.returncode == 0, first.stderr
    assert first.stderr == ""
    assert first.stdout == f"Saved CSV: {csv_path}\n"
    saved_bytes = csv_path.read_bytes()
    assert saved_bytes.startswith(b"\xef\xbb\xbf")

    second = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
    assert second.returncode == 2
    assert second.stdout == ""
    assert "already exists" in second.stderr
    assert csv_path.read_bytes() == saved_bytes
