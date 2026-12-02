# See LICENSE and NOTICE.
import csv
import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from pace_sim2real.utils.sample_period import resolve_sample_period

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/pace/csv_data_converter.py"
spec = importlib.util.spec_from_file_location("csv_converter", SCRIPT)
converter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(converter)
X3 = "Isaac-Pace-Sevnce-X3mini-v0"
SAMPLE = ROOT / "data/Isaac-Pace-Sevnce-X5-v0/motor_sweep_simulated/data.csv"


def write_frames(path, legs, wheels, *, dt=0.002):
    """Distinct explicit signals in reversed CSV order expose column swaps."""
    fields = [
        (name, suffix, value)
        for names, suffixes in ((legs, ("joint_q", "joint_q_des")), (wheels, ("joint_dq", "joint_dq_des")))
        for index, name in enumerate(names)
        for suffix, value in (("feedback_valid", 1), (suffixes[0], 10 + index), (suffixes[1], 20 + index))
    ][::-1]
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["time_s", *(f"{name}.{suffix}" for name, suffix, _ in fields)])
        for i in range(3):
            writer.writerow([i * dt, *(value for _, _, value in fields)])


def task_config(monkeypatch, legs=None, wheels=None):
    from pace_sim2real.utils import sample_period

    cfg = SimpleNamespace(
        sim2real=SimpleNamespace(
            leg_order=["a", "b"],
            wheel_order=["u", "v"],
            reference_leg_order=legs,
            reference_wheel_order=wheels,
        ),
        sim=SimpleNamespace(dt=0.002),
        decimation=1,
    )
    monkeypatch.setattr(sample_period, "load_recording_task", lambda task: cfg)
    return cfg


def run(path, *args, task=X3):
    return subprocess.run(
        [sys.executable, SCRIPT, path, "--task", task, *args],
        cwd=path.parent.parent,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("legs,wheels", [(["b", "a"], ["speed"]), (["b", "a"], []), ([], ["speed"])])
def test_mapping(tmp_path, legs, wheels):
    names = legs + wheels
    cols = [
        (name, key)
        for name in reversed(names)
        for key in ("feedback_valid", "joint_dq_des", "joint_q_des", "joint_dq", "joint_q", "temp")
    ]
    path = tmp_path / "frames.csv"
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["time_s", *(f"{n}.{k}" for n, k in cols)])
        for i in range(5):
            writer.writerow([
                0.1 + i * 0.002,
                *(
                    (
                        int(not (i in (0, 4) and n == names[i % len(names)]))
                        if k == "feedback_valid"
                        else 10 * names.index(n) + i + len(k)
                    )
                    for n, k in cols
                ),
            ])
    data, groups, lines, counts = converter._read(path, legs, wheels, task_groups=(tuple(legs), tuple(wheels)))
    assert groups == [legs, wheels] and lines == [3, 4, 5] and counts == (5, 1, 1)
    keys = {"time"}
    for group, field, suffix in ((legs, "pos", "joint_q"), (wheels, "vel", "joint_dq")):
        for prefix, k in (("", suffix), ("des_", suffix + "_des")):
            if group:
                key = prefix + "dof_" + field
                keys.add(key)
                expected = [[10 * names.index(n) + i + len(k) for n in group] for i in range(1, 4)]
                torch.testing.assert_close(data[key], torch.tensor(expected, dtype=torch.float32))
    assert set(data) == keys


HEADER = "time_s,p.feedback_valid,p.joint_q,p.joint_q_des"


@pytest.mark.parametrize(
    "header,rows,match",
    [
        (HEADER, ["0,1,0,0", "1,0,,0", "2,1,0,0"], "line 3.*p"),
        (HEADER, ["0,0,,0", "1,0,,0"], "two"),
        (HEADER, ["0,1,0,0"], "two"),
        (HEADER, ["0,1,,0"], "line 2.*p.joint_q"),
        (HEADER, ["0,1,inf,0"], "line 2.*p.joint_q"),
        (HEADER, ["0,1,1e39,0"], "line 2.*p.joint_q"),
        (HEADER, ["0,2,0,0"], "feedback_valid"),
        (HEADER, ["0,1,0"], "fields"),
        (HEADER, ["nan,1,0,0"], "line 2.*time_s"),
        (HEADER, ["1,1,0,0", "1,1,0,0"], "line 3"),
        (HEADER, ["1,1,0,0", "0,1,0,0"], "line 3"),
        (HEADER + ",p.joint_q", [], "duplicate"),
        (HEADER.replace("p.joint_q_des", "p.temp"), [], "p.joint_q_des"),
        (HEADER + ",bad.joint_q", [], "bad"),
    ],
)
def test_bad_csv(tmp_path, header, rows, match):
    path = tmp_path / "bad.csv"
    path.write_text("\n".join([header, *rows]))
    with pytest.raises((KeyError, ValueError), match=match):
        converter._read(path, ["p"], [], task_groups=(("p",), ()))


def test_grid():
    for dt in (0.002, 0.0025):
        time = 0.004 + torch.arange(20, dtype=torch.float64) * dt
        assert resolve_sample_period(time, 0.0025, range(2, 22)) == pytest.approx(dt)
    time[5] += 5e-8
    assert resolve_sample_period(time, 0.0025, range(2, 22)) == 0.0025
    time[5] += 0.0003
    with pytest.raises(ValueError, match="line 7"):
        resolve_sample_period(time, 0.0025, range(2, 22))


def test_feasible_grid_with_endpoint_jitter():
    steps = torch.arange(5, dtype=torch.float64)
    expected = steps * 0.003
    time = expected.clone()
    time[2] -= 9e-5
    time[-1] += 9e-5
    # The end-to-end average is too large for frame 2, but a common period exists.
    assert not torch.allclose(time, steps * (time[-1] / 4), rtol=1e-5, atol=1e-4)
    dt = resolve_sample_period(time, 0.0025, range(2, 7))
    torch.testing.assert_close(time, steps * dt, rtol=1e-5, atol=1e-4)


def test_competing_writes_and_failure(tmp_path, monkeypatch):
    dest = tmp_path / "same.pt"

    def save(i):
        try:
            converter._save(dest, torch.tensor(i))
            return i
        except ValueError:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(save, [1, 2]))
    assert results.count(None) == 1
    assert torch.load(dest, weights_only=True).item() in results

    def fail(*_):
        raise OSError("simulated write failure")

    monkeypatch.setattr(torch, "save", fail)
    with pytest.raises(OSError):
        converter._save(tmp_path / "new.pt", {})
    assert list(tmp_path.iterdir()) == [dest]


def test_cli_paths_and_tasks(tmp_path):
    directory = tmp_path / "input"
    directory.mkdir()
    path = directory / "test.csv"
    from pace_sim2real.utils.collection_contracts import resolve_joint_groups
    from pace_sim2real.utils.sample_period import load_recording_task

    task = "Isaac-Pace-Anymal-D-v0"
    cfg = load_recording_task(task)
    legs, wheels = resolve_joint_groups(cfg.sim2real)
    write_frames(path, legs, wheels, dt=cfg.sim.dt * cfg.decimation)
    for args, name in (([], "chirp_data.pt"), (["--output", "other.pt"], "other.pt")):
        proc = run(path, *args, task=task)
        assert proc.returncode == 0, proc.stderr
        assert set(torch.load(directory / name, weights_only=True)) == {"time", "dof_pos", "des_dof_pos"}
    alias = directory / "alias.pt"
    os.link(path, alias)
    for dest in (directory / "chirp_data.pt", path, alias):
        before = dest.read_bytes()
        proc = run(path, "--output", dest, task=task)
        assert proc.returncode and "--output" in proc.stderr and dest.read_bytes() == before
    assert run(path, task="no-such-task-v0").returncode


@pytest.mark.skipif(not SAMPLE.exists(), reason="Local motor sweep CSV unavailable")
def test_supplied_sample(tmp_path, monkeypatch, capsys):
    from pace_sim2real.utils import sample_period
    from pace_sim2real.utils.collection_contracts import load_reference_data

    dest = tmp_path / "converted.pt"
    wheels = ["LF_WHEEL", "RF_WHEEL", "LH_WHEEL", "RH_WHEEL"]
    task = sample_period.load_recording_task(X3)
    task.sim2real.reference_leg_order = []
    task.sim2real.reference_wheel_order = wheels
    monkeypatch.setattr(sample_period, "load_recording_task", lambda _: task)
    with SAMPLE.open(newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        rows_raw = list(reader)
    renamed = []
    for field in header:
        prefix, dot, suffix = field.rpartition(".")
        new_name = f"{prefix}.joint_{suffix}"
        renamed.append(
            new_name if dot and suffix in ("q", "q_des", "dq", "dq_des") and new_name not in header else field
        )
    source = tmp_path / "renamed.csv"
    with source.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(renamed)
        writer.writerows(rows_raw)
    converter.main([str(source), "--task", X3, "--output", str(dest)])
    stdout = capsys.readouterr().out
    assert "retained=9998 trimmed_start=2 trimmed_end=0" in stdout and "Control period: 0.002 s" in stdout
    cfg = SimpleNamespace(leg_order=["leg"], wheel_order=wheels, reference_leg_order=[])
    with SAMPLE.open(newline="") as f:
        rows = list(csv.DictReader(f))[2:]
    data = torch.load(dest, weights_only=True)
    assert set(data) == {"time", "dof_vel", "des_dof_vel"}
    assert torch.equal(data["time"], torch.tensor([float(r["time_s"]) for r in rows], dtype=torch.float64))
    for key, suffix in (("dof_vel", "dq"), ("des_dof_vel", "dq_des")):
        columns = [f"{n}.joint_{suffix}" if f"{n}.joint_{suffix}" in header else f"{n}.{suffix}" for n in wheels]
        expected = torch.tensor([[float(r[column]) for column in columns] for r in rows], dtype=torch.float32)
        torch.testing.assert_close(data[key], expected, atol=0, rtol=0)
    loaded = load_reference_data(dest, cfg, 0.002)
    assert loaded["time"][0] == 0 and torch.equal(loaded["original_time"], data["time"])
    with pytest.raises(ValueError, match="interval"):
        load_reference_data(dest, cfg, 0.0025)
    wrong = run(source, "--output", tmp_path / "wrong.pt", task="Isaac-Pace-Sevnce-X5-v0")
    assert wrong.returncode and "LF_WHEEL" in wrong.stderr and not (tmp_path / "wrong.pt").exists()


@pytest.mark.parametrize(
    "legs,wheels,expected_legs,expected_wheels",
    [
        (None, None, ["a", "b"], ["u", "v"]),
        (["b", "a"], ["v"], ["b", "a"], ["v"]),
        ([], ["v", "u"], [], ["v", "u"]),
        (["b"], [], ["b"], []),
    ],
)
def test_reference_selection_through_main(tmp_path, monkeypatch, capsys, legs, wheels, expected_legs, expected_wheels):
    from pace_sim2real.utils.collection_contracts import load_reference_data

    cfg = task_config(monkeypatch, legs, wheels)
    source = tmp_path / "frames.csv"
    write_frames(source, ["a", "b"], ["u", "v"])
    converter.main([str(source), "--task", "test-task"])
    data = load_reference_data(tmp_path / "chirp_data.pt", cfg.sim2real, 0.002)
    expected_keys = {"time", "original_time"}
    for names, full, suffix in ((expected_legs, ["a", "b"], "pos"), (expected_wheels, ["u", "v"], "vel")):
        for prefix, offset in (("", 10), ("des_", 20)):
            key = prefix + "dof_" + suffix
            if names:
                expected_keys.add(key)
                expected = torch.tensor([[offset + full.index(n) for n in names]] * 3, dtype=torch.float32)
                assert torch.equal(data[key], expected) and data[key].dtype == torch.float32
    assert set(data) == expected_keys
    assert data["time"].dtype == torch.float64
    assert torch.equal(data["original_time"], torch.tensor([0, 0.002, 0.004], dtype=torch.float64))
    stdout = capsys.readouterr().out
    for field, names in (("reference_leg_order", expected_legs), ("reference_wheel_order", expected_wheels)):
        assert f"env.sim2real.{field}={json.dumps(names)}" in stdout


@pytest.mark.parametrize(
    "legs,wheels,error",
    [
        ([], [], "at least one"),
        (["a", "a"], [], "Duplicate"),
        (["u"], [], "wrong-type"),
        ([], ["missing"], "unknown"),
        ("a", [], "wrong-type"),
    ],
)
def test_bad_reference_config_leaves_no_output(tmp_path, monkeypatch, capsys, legs, wheels, error):
    task_config(monkeypatch, legs, wheels)
    source = tmp_path / "frames.csv"
    write_frames(source, ["a", "b"], ["u", "v"])
    with pytest.raises(SystemExit) as exc:
        converter.main([str(source), "--task", "test-task"])
    assert exc.value.code == 1 and error in capsys.readouterr().err
    assert not (tmp_path / "chirp_data.pt").exists()


@pytest.mark.parametrize("missing", ["joint_q", "joint_q_des", "feedback_valid", "all", "telemetry", "default"])
def test_missing_declared_fields(tmp_path, monkeypatch, capsys, missing):
    task_config(monkeypatch, None if missing == "default" else ["a"], [])
    source = tmp_path / "frames.csv"
    fields = ["time_s", "a.feedback_valid", "a.joint_q", "a.joint_q_des", "b.temp"]
    if missing in ("all", "default"):
        fields = [f for f in fields if not f.startswith("a.")]
    elif missing == "telemetry":
        fields = ["time_s", "a.temp"]
    else:
        fields.remove("a." + missing)
    source.write_text(",".join(fields) + "\n")
    with pytest.raises(SystemExit) as exc:
        converter.main([str(source), "--task", "test-task"])
    error = capsys.readouterr().err
    assert exc.value.code == 1
    if missing in ("all", "default"):
        assert "Missing declared CSV joints: a" in error
    elif missing == "telemetry":
        assert "Missing required CSV columns: a.joint_q, a.joint_q_des, a.feedback_valid" in error
    else:
        assert f"Missing required CSV columns: a.{missing}" in error
    assert not (tmp_path / "chirp_data.pt").exists()


def test_missing_diagnostics_follow_declared_order(tmp_path, monkeypatch, capsys):
    task_config(monkeypatch, ["b", "a"], ["v", "u"])
    source = tmp_path / "frames.csv"
    source.write_text("time_s,a.temp,u.temp\n")
    with pytest.raises(SystemExit):
        converter.main([str(source), "--task", "test-task"])
    assert "Missing declared CSV joints: b, v" in capsys.readouterr().err
    source.write_text("time_s,a.temp,b.temp,u.temp,v.temp\n")
    with pytest.raises(SystemExit):
        converter.main([str(source), "--task", "test-task"])
    assert (
        "Missing required CSV columns: b.joint_q, b.joint_q_des, b.feedback_valid, "
        "a.joint_q, a.joint_q_des, a.feedback_valid, "
        "v.joint_dq, v.joint_dq_des, v.feedback_valid, "
        "u.joint_dq, u.joint_dq_des, u.feedback_valid"
        in capsys.readouterr().err
    )
    assert not (tmp_path / "chirp_data.pt").exists()


@pytest.mark.parametrize(
    "extra,values",
    [
        ("b.feedback_valid,b.joint_q,b.joint_q_des", ["0,nan,broken", "1,inf,broken", "0,,"]),
        ("b.feedback_valid", ["invalid", "0", "1"]),
        ("b.temp", ["bad", "", "nan"]),
    ],
)
def test_unselected_signals_do_not_affect_frames(tmp_path, monkeypatch, extra, values):
    task_config(monkeypatch, ["a"], [])
    source = tmp_path / "frames.csv"
    header = HEADER.replace("p.", "a.") + "," + extra
    source.write_text(header + "\n" + "\n".join(f"{i * 0.002},1,2,3,{value}" for i, value in enumerate(values)))
    converter.main([str(source), "--task", "test-task"])
    data = torch.load(tmp_path / "chirp_data.pt", weights_only=True)
    assert set(data) == {"time", "dof_pos", "des_dof_pos"}
    assert torch.equal(data["dof_pos"], torch.full((3, 1), 2.0))
    assert len(data["time"]) == 3


@pytest.mark.parametrize("old_only", [False, True])
def test_new_signal_names_are_required_and_take_precedence(tmp_path, monkeypatch, capsys, old_only):
    task_config(monkeypatch, ["a"], ["u"])
    source = tmp_path / "frames.csv"
    header = "time_s,a.feedback_valid,u.feedback_valid,a.q,a.q_des,u.dq,u.dq_des"
    row = "1,1,100,200,300,400"
    if not old_only:
        header += ",a.joint_q,a.joint_q_des,u.joint_dq,u.joint_dq_des"
        row += ",1,2,3,4"
    source.write_text(header + "\n" + "\n".join(f"{i * 0.002},{row}" for i in range(3)))
    if old_only:
        with pytest.raises(SystemExit) as exc:
            converter.main([str(source), "--task", "test-task"])
        assert exc.value.code == 1
        assert (
            "Missing required CSV columns: a.joint_q, a.joint_q_des, u.joint_dq, u.joint_dq_des"
            in capsys.readouterr().err
        )
        assert not (tmp_path / "chirp_data.pt").exists()
    else:
        converter.main([str(source), "--task", "test-task"])
        data = torch.load(tmp_path / "chirp_data.pt", weights_only=True)
        for key, value in (("dof_pos", 1), ("des_dof_pos", 2), ("dof_vel", 3), ("des_dof_vel", 4)):
            assert torch.equal(data[key], torch.full((3, 1), float(value)))
