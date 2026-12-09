# SPDX-License-Identifier: Apache-2.0
"""Formal verification driver for Issue #23: runs unmodified scripts/pace/fit.py main()."""

from __future__ import annotations

import importlib.util
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _mib(nbytes: int) -> float:
    return round(nbytes / (1024 * 1024), 1)


def _gpu_pid_mib(pid: int) -> float | None:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory", "--format=csv,noheader,nounits"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        total = 0.0
        found = False
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 2 and int(parts[0]) == pid:
                total += float(parts[1])
                found = True
        return round(total, 1) if found else 0.0
    except Exception:
        return None


class _Monitor:
    def __init__(self, pid: int, interval: float = 0.05):
        self.pid = pid
        self.interval = interval
        self.stop_event = threading.Event()
        self.max_pid_mib = 0.0
        self.max_device_used_mib = 0.0
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        import torch

        while not self.stop_event.is_set():
            try:
                free_b, total_b = torch.cuda.mem_get_info()
                used = (total_b - free_b) / (1024 * 1024)
                if used > self.max_device_used_mib:
                    self.max_device_used_mib = used
            except Exception:
                pass
            pid_mib = _gpu_pid_mib(self.pid)
            if pid_mib is not None and pid_mib > self.max_pid_mib:
                self.max_pid_mib = pid_mib
            self.stop_event.wait(self.interval)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=2.0)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _validate_run_dir(run_dir: Path, expect_progress: bool) -> dict:
    import torch

    plotter = _load_module("pace_verify_plot", ROOT / "scripts/pace/plot_trajectory.py")
    config = torch.load(run_dir / "config.pt", map_location="cpu", weights_only=True)
    mean0 = torch.load(run_dir / "mean_000.pt", map_location="cpu", weights_only=True)
    best = plotter.load_result(run_dir / "best_result.pt")
    tb_files = list(run_dir.glob("events.out.tfevents.*"))
    assert len(tb_files) >= 1 and tb_files[0].stat().st_size > 0, "Missing TensorBoard events"
    assert isinstance(config, dict) and "dt" in config
    assert isinstance(mean0, torch.Tensor) and mean0.ndim == 1 and torch.isfinite(mean0).all()
    info = {
        "schema_version": best["schema_version"],
        "generation": best["generation"],
        "candidate_index": best["candidate_index"],
        "score": best["score"],
        "position_rmse": best["position_rmse"],
        "velocity_rmse": best["velocity_rmse"],
        "sim_dof_pos_shape": list(best["sim_dof_pos"].shape) if "sim_dof_pos" in best else None,
        "sim_dof_vel_shape": list(best["sim_dof_vel"].shape) if "sim_dof_vel" in best else None,
        "tb_events": len(tb_files),
        "progress_checked": False,
    }
    if expect_progress:
        progress = torch.load(run_dir / "progress.pt", map_location="cpu", weights_only=True)
        assert "scores_buffer" in progress and "sim_params_buffer" in progress
        assert progress["scores_buffer"].ndim == 2 and torch.isfinite(progress["scores_buffer"]).all()
        info["progress_checked"] = True
        info["scores_buffer_shape"] = list(progress["scores_buffer"].shape)
    return info


def main():
    argv = sys.argv[1:]
    expect_progress = any("save_optimization_process=true" in a.lower() for a in argv)
    work_dir = Path(tempfile.mkdtemp(prefix="pace_verify_run_"))
    orig_cwd = os.getcwd()
    os.chdir(work_dir)
    os.environ["PACE_ROOT"] = str(ROOT)

    fit_mod = _load_module("pace_verify_fit", ROOT / "scripts/pace/fit.py")
    import torch

    pid = os.getpid()
    monitor = _Monitor(pid)
    monitor.start()

    gen_times: list[dict] = []
    orig_fit_ref = fit_mod.fit_reference
    captured: dict = {}

    def wrapped_fit_reference(env, data, opt, *, control=None):
        orig_evolve = opt.evolve
        t_last = [time.perf_counter()]

        def timed_evolve():
            t_ev0 = time.perf_counter()
            gen = opt.iteration_counter
            res = orig_evolve()
            torch.cuda.synchronize()
            now = time.perf_counter()
            gen_times.append({
                "gen": gen,
                "total_s": round(now - t_last[0], 3),
                "evolve_s": round(now - t_ev0, 3),
                "gen_best_score": round(float(opt.scores_buffer[gen].min().item()), 8),
            })
            print(f"[VERIFY_GEN] {json.dumps(gen_times[-1])}", flush=True)
            t_last[0] = now
            return res

        opt.evolve = timed_evolve
        out = orig_fit_ref(env, data, opt, control=control)
        torch.cuda.synchronize()
        free_b, total_b = torch.cuda.mem_get_info()
        captured.update({
            "log_dir": str(opt.log_dir),
            "torch_peak_alloc_mib": _mib(torch.cuda.max_memory_allocated()),
            "torch_peak_reserved_mib": _mib(torch.cuda.max_memory_reserved()),
            "end_device_used_mib": _mib(total_b - free_b),
            "end_device_free_mib": _mib(free_b),
            "end_pid_nvml_mib": _gpu_pid_mib(pid),
            "monitor_max_pid_mib": round(monitor.max_pid_mib, 1),
            "monitor_max_device_used_mib": round(monitor.max_device_used_mib, 1),
            "cpu_max_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1),
            "gen_times": gen_times,
        })
        # Validate best_result/config/mean/TB before Kit exits; close opt first if progress.pt needed.
        if expect_progress:
            opt.close()
        captured["artifacts"] = _validate_run_dir(opt.log_dir, expect_progress=expect_progress)
        print(f"[VERIFY_METRICS] {json.dumps(captured)}", flush=True)
        return out

    fit_mod.fit_reference = wrapped_fit_reference
    try:
        fit_mod.main(argv)
    finally:
        monitor.stop()
        os.chdir(orig_cwd)
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
