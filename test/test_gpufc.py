#!/usr/bin/env python3
#
#   test_gpufc.py (C) 2021-2026, Peter Sulyok
#   Unit tests for smfc.GpuFc() class.
#
import json
import subprocess
from typing import List
import pytest
from mock import MagicMock
from pytest_mock import MockerFixture
from smfc.config import Config
from smfc.gpufc import SMI_TIMEOUT
from .test_config_builders import create_gpu_config
from .test_fixtures import TestData
from .test_fc_helpers import assert_fc_base_contract, build_gpu_fc, make_bare_gpu_fc

# Field order for the parametrized explicit-configuration init test (GPU-specific gpu_type/ids + base fields).
INIT_FIELDS = ["gpu_type", "gpu_device_ids", "ipmi_zone", "temp_calc", "steps", "sensitivity", "polling",
               "min_temp", "max_temp", "min_level", "max_level", "smoothing"]


def _amd_smi_json(*hotspots) -> str:
    """Build the output of `amd-smi metric -t --json` with the given hotspot sensor of each GPU."""
    return json.dumps({"gpu_data": [{"gpu": i, "temperature": {"hotspot": h}} for i, h in enumerate(hotspots)]})


# Temperature sections in the layout of recorded `amd-smi metric --json` outputs. A data center GPU (MI300X) has no edge
# sensor, and its extra sensors are lists and nested objects. An integrated GPU has an edge sensor only.
AMD_SMI_MI300X = {"edge": "N/A", "hotspot": {"value": 58, "unit": "C"}, "mem": {"value": 40, "unit": "C"},
                  "hbm_stacks": ["N/A", "N/A"], "mid": ["N/A", "N/A"], "aid": ["N/A", "N/A"],
                  "xcd": {"xcp_0": ["N/A", "N/A"]}}
AMD_SMI_DISCRETE = {"edge": {"value": 28, "unit": "C"}, "hotspot": {"value": 38, "unit": "C"},
                    "mem": {"value": 48, "unit": "C"}, "hbm_stacks": ["N/A", "N/A"], "mid": ["N/A", "N/A"],
                    "aid": ["N/A", "N/A"], "xcd": "N/A"}
AMD_SMI_INTEGRATED = {"edge": {"value": 42, "unit": "C"}, "hotspot": "N/A", "mem": "N/A", "hbm_stacks": "N/A",
                      "mid": "N/A", "aid": "N/A", "xcd": "N/A"}


class TestGpuFc:
    """Unit test class for smfc.GpuFc() class"""

    @pytest.mark.parametrize(
        INIT_FIELDS,
        [
            pytest.param("nvidia", [0], [0], Config.CALC_MIN, 4, 2, 2, 32, 48, 35, 100, 1, id="1nvidia-zone0-min"),
            pytest.param("nvidia", [0, 1], [1], Config.CALC_AVG, 4, 2, 2, 32, 48, 35, 100, 3,
                         id="2nvidia-zone1-avg-smooth3"),
            pytest.param("amd", [0, 1, 2, 3], [2], Config.CALC_AVG, 4, 2, 2, 32, 48, 35, 100, 1, id="4amd-zone2-avg"),
        ],
    )
    def test_init_sets_attributes_from_config(self, mocker: MockerFixture, td: TestData, gpu_type: str,
                                              gpu_device_ids: List[int], ipmi_zone: List[int], temp_calc: int,
                                              steps: int, sensitivity: float, polling: float, min_temp: float,
                                              max_temp: float, min_level: int, max_level: int, smoothing: int):
        """Positive unit test for GpuFc.__init__() method. It contains the following steps:
        - mock builtins.print, smfc.GpuFc._exec_smi (via build_gpu_fc); Ipmi.__new__ stub
        - build a GpuFc via build_gpu_fc() for the parametrized (gpu_type, gpu_device_ids, base fields)
        - ASSERT: the base-class contract holds (log/ipmi refs, name, count, configured fields; no hwmon)
        - ASSERT: fc.config.gpu_type matches the parametrized gpu_type
        - ASSERT: fc.config.gpu_device_ids matches the parametrized gpu_device_ids
        - ASSERT: fc.config.nvidia_smi_path equals the generated nvidia-smi command (nvidia case)
        - ASSERT: fc.config.rocm_smi_path equals the generated rocm-smi command (amd case)
        - ASSERT: fc.config.amd_temp_sensor == 0 (amd case)
        - ASSERT: fc.device_names() returns the gpu<id> labels derived from gpu_device_ids
        """
        count = len(gpu_device_ids)
        cfg_values = {"ipmi_zone": ipmi_zone, "temp_calc": temp_calc, "steps": steps, "sensitivity": sensitivity,
                      "polling": polling, "min_temp": min_temp, "max_temp": max_temp, "min_level": min_level,
                      "max_level": max_level, "smoothing": smoothing}
        if gpu_type == "nvidia":
            smi_cmd = td.create_nvidia_smi_command(count)
            smi_kwargs = {"nvidia_smi_path": smi_cmd}
        else:
            smi_cmd = td.create_rocm_smi_command(count)
            smi_kwargs = {"rocm_smi_path": smi_cmd}
        h = build_gpu_fc(mocker, gpu_type=gpu_type, gpu_device_ids=gpu_device_ids, **cfg_values, **smi_kwargs)
        assert_fc_base_contract(h.fc, h.cfg, count=count, expected=cfg_values, log=h.log, ipmi=h.ipmi,
                                has_hwmon=False)
        assert h.fc.config.gpu_type == gpu_type
        assert h.fc.config.gpu_device_ids == gpu_device_ids
        if gpu_type == "nvidia":
            assert h.fc.config.nvidia_smi_path == smi_cmd
        else:
            assert h.fc.config.rocm_smi_path == smi_cmd
            assert h.fc.config.amd_temp_sensor == 0
        # device_names() synthesizes gpu<id> labels from gpu_device_ids for the snapshot/exporter path.
        assert h.fc.device_names() == [f"gpu{gid}" for gid in gpu_device_ids]

    def test_init_applies_defaults(self, mocker: MockerFixture):
        """Positive unit test for GpuFc.__init__() method with default configuration. It contains the following steps:
        - mock builtins.print, smfc.GpuFc._exec_smi (via build_gpu_fc); Ipmi.__new__ stub
        - build a GpuFc from a default GPU config (only enabled is set)
        - ASSERT: the base-class contract holds with the Config.DV_GPU_* default values; no hwmon
        - ASSERT: fc.config.gpu_type == Config.DV_GPU_TYPE
        - ASSERT: fc.config.gpu_device_ids == Config.parse_gpu_ids(Config.DV_GPU_DEVICE_IDS)
        - ASSERT: fc.config.nvidia_smi_path == Config.DV_GPU_NVIDIA_SMI_PATH
        - ASSERT: fc.config.amd_temp_sensor == Config.DV_GPU_AMD_TEMP_SENSOR
        """
        count = len(Config.parse_gpu_ids(Config.DV_GPU_DEVICE_IDS))
        expected = {"ipmi_zone": [Config.HD_ZONE], "temp_calc": Config.CALC_AVG, "steps": Config.DV_GPU_STEPS,
                    "sensitivity": Config.DV_GPU_SENSITIVITY, "polling": Config.DV_GPU_POLLING,
                    "min_temp": Config.DV_GPU_MIN_TEMP, "max_temp": Config.DV_GPU_MAX_TEMP,
                    "min_level": Config.DV_GPU_MIN_LEVEL, "max_level": Config.DV_GPU_MAX_LEVEL,
                    "smoothing": Config.DV_GPU_SMOOTHING}
        h = build_gpu_fc(mocker)
        assert_fc_base_contract(h.fc, h.cfg, count=count, expected=expected, log=h.log, ipmi=h.ipmi,
                                has_hwmon=False)
        assert h.fc.config.gpu_type == Config.DV_GPU_TYPE
        assert h.fc.config.gpu_device_ids == Config.parse_gpu_ids(Config.DV_GPU_DEVICE_IDS)
        assert h.fc.config.nvidia_smi_path == Config.DV_GPU_NVIDIA_SMI_PATH
        assert h.fc.config.amd_temp_sensor == Config.DV_GPU_AMD_TEMP_SENSOR

    @pytest.mark.parametrize(
        "smi_paths, logged, not_logged",
        [
            pytest.param({"amd_smi_path": "/opt/amd-smi"}, "amd_smi_path = /opt/amd-smi", "rocm_smi_path",
                         id="amd-smi"),
            pytest.param({"rocm_smi_path": "/opt/rocm-smi"}, "rocm_smi_path = /opt/rocm-smi", "amd_smi_path",
                         id="rocm-smi"),
        ],
    )
    def test_init_logs_used_amd_command(self, mocker: MockerFixture, smi_paths: dict, logged: str, not_logged: str):
        """Positive unit test for GpuFc.__init__() method on AMD. It contains the following steps:
        - mock builtins.print, smfc.GpuFc._exec_smi (via build_gpu_fc); Ipmi.__new__ stub
        - build an AMD GpuFc via build_gpu_fc() with the parametrized SMI path
        - ASSERT: the initial temperature (40C) is read with the parser of the configured command
        - ASSERT: the configuration log contains the path of the used command only
        """
        f = "TestGpuFc.test_init_logs_used_amd_command"
        h = build_gpu_fc(mocker, gpu_type="amd", gpu_device_ids=[0, 1], **smi_paths)
        output = " ".join(str(c) for c in print.call_args_list)     # pylint: disable=no-member
        assert h.fc.last_per_device_temps == [40.0, 40.0], f"{f}: temperatures"
        assert logged in output, f"{f}: used command: {output}"
        assert not_logged not in output, f"{f}: other command: {output}"

    @pytest.mark.parametrize(
        "device_ids",
        [
            pytest.param("#, 0, 1", id="special-char"),
            pytest.param("-1, 0, 1", id="negative-id"),
            pytest.param("0, 101, 1", id="id-over-100"),
        ],
    )
    def test_init_rejects_invalid_device_ids(self, device_ids: str):
        """Negative unit test for Config.parse_gpu_ids() / create_gpu_config(). It contains the following steps:
        - mock nothing (pure config-layer validation; GpuFc is never constructed)
        - call Config.parse_gpu_ids(device_ids) with an invalid id string (special char, negative, > 100)
        - feed the result into create_gpu_config(enabled=True, gpu_device_ids=...)
        - ASSERT: a ValueError is raised during parsing/validation
        """
        with pytest.raises(ValueError):
            create_gpu_config(enabled=True, gpu_device_ids=Config.parse_gpu_ids(device_ids))

    # pylint: disable=protected-access
    @pytest.mark.parametrize(
        "args",
        [
            pytest.param(["--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"], id="nvidia-query"),
            pytest.param(["0", "1", "2", "3"], id="device-ids"),
        ],
    )
    def test_exec_smi_builds_command(self, mocker: MockerFixture, args: List[str]):
        """Positive unit test for GpuFc._exec_smi() method. It contains the following steps:
        - mock subprocess.run (MagicMock returning a CompletedProcess with stdout="40")
        - build a bare GpuFc via make_bare_gpu_fc() (no super().__init__())
        - call fc._exec_smi(smi_path, args) with the parametrized argument list
        - ASSERT: subprocess.run is called with ([smi_path] + args, capture_output=True, check=False, text=True,
          timeout=SMI_TIMEOUT)
        - ASSERT: subprocess.run is called exactly once
        """
        fc = make_bare_gpu_fc()
        smi_path = "nvidia-smi"
        mock_run = MagicMock(return_value=subprocess.CompletedProcess([], returncode=0, stdout="40", stderr=""))
        mocker.patch("subprocess.run", mock_run)
        fc._exec_smi(smi_path, args)
        mock_run.assert_called_with([smi_path] + args, capture_output=True, check=False, text=True,
                                    timeout=SMI_TIMEOUT)
        assert mock_run.call_count == 1

    @pytest.mark.parametrize("smi_path", ["nvidia-smi", "rocm-smi"], ids=["nvidia", "amd"])
    def test_exec_smi_raises_on_timeout(self, mocker: MockerFixture, smi_path: str):
        """Negative unit test for GpuFc._exec_smi() method. It contains the following steps:
        - mock subprocess.run to raise subprocess.TimeoutExpired (the SMI command does not answer)
        - build a bare GpuFc via make_bare_gpu_fc() (no super().__init__())
        - call fc._exec_smi(smi_path, ["-t"])
        - ASSERT: SMI_TIMEOUT is 15 seconds, and subprocess.run receives it as `timeout=`
        - ASSERT: RuntimeError is raised (not subprocess.TimeoutExpired) and names the command, so
          FanController.get_temp() reuses the cached temperature within the error_tolerance budget
        """
        f = "TestGpuFc.test_exec_smi_raises_on_timeout"
        fc = make_bare_gpu_fc()
        mock_run = MagicMock(side_effect=subprocess.TimeoutExpired(cmd=smi_path, timeout=SMI_TIMEOUT))
        mocker.patch("subprocess.run", mock_run)
        with pytest.raises(RuntimeError) as cm:
            fc._exec_smi(smi_path, ["-t"])
        assert SMI_TIMEOUT == 15, f"{f}: timeout value"
        assert mock_run.call_args.kwargs["timeout"] == SMI_TIMEOUT, f"{f}: timeout= passed through"
        assert f"{smi_path} timed out after 15 seconds" in str(cm.value), f"{f}: message: {cm.value}"

    def test_exec_smi_raises_on_missing_command(self):
        """Negative unit test for GpuFc._exec_smi() method. It contains the following steps:
        - mock nothing (the real subprocess.run is used so the missing binary triggers OS error)
        - build a bare GpuFc via make_bare_gpu_fc() (no super().__init__())
        - call fc._exec_smi("/nonexistent/command", ["0", "1"])
        - ASSERT: FileNotFoundError is raised
        """
        fc = make_bare_gpu_fc()
        with pytest.raises(FileNotFoundError):
            fc._exec_smi("/nonexistent/command", ["0", "1"])

    @pytest.mark.parametrize(
        "gpu_type, amd_temp, count, temperatures",
        [
            pytest.param("nvidia", 0, 1, [32.0], id="1nvidia"),
            pytest.param("nvidia", 0, 2, [33.0, 34.0], id="2nvidia"),
            pytest.param("amd", 0, 4, [33.0, 34.0, 35.0, 38.0], id="4amd-junction"),
            pytest.param("amd", 0, 2, [36.0, 37.0], id="2amd-junction"),
            pytest.param("amd", 1, 2, [36.0, 37.0], id="2amd-edge"),
            pytest.param("amd", 2, 2, [36.0, 37.0], id="2amd-memory"),
            pytest.param("amd-smi", 0, 4, [33.0, 34.0, 35.0, 38.0], id="4amdsmi-junction"),
            pytest.param("amd-smi", 1, 2, [36.0, 37.0], id="2amdsmi-edge"),
            pytest.param("amd-smi", 2, 2, [36.0, 37.0], id="2amdsmi-memory"),
        ],
    )
    def test_get_nth_temp_reads_smi(self, td: TestData, gpu_type: str, amd_temp: int, count: int,
                                    temperatures: List[float]):
        """Positive unit test for GpuFc._get_nth_temp() method. It contains the following steps:
        - mock nothing in-process; uses a real on-disk nvidia-smi / rocm-smi / amd-smi fake command from TestData
        - create the fake smi command file emitting the parametrized per-device temperatures
        - build a bare GpuFc via make_bare_gpu_fc(config=...) configured for the gpu_type / amd_temp_sensor
        - for each device index i, call fc._get_nth_temp(i)
        - ASSERT: the returned temperature equals temperatures[i] plus the AMD sensor offset (0/-2/-5)
        """
        if gpu_type == "nvidia":
            smi_cmd = td.create_nvidia_smi_command(count, temperatures)
            cfg = create_gpu_config(gpu_type=gpu_type, gpu_device_ids=list(range(count)), polling=2,
                                    amd_temp_sensor=amd_temp, nvidia_smi_path=smi_cmd)
        elif gpu_type == "amd-smi":
            smi_cmd = td.create_amd_smi_command(count, temperatures)
            cfg = create_gpu_config(gpu_type="amd", gpu_device_ids=list(range(count)), polling=2,
                                    amd_temp_sensor=amd_temp, amd_smi_path=smi_cmd)
        else:
            smi_cmd = td.create_rocm_smi_command(count, temperatures)
            cfg = create_gpu_config(gpu_type=gpu_type, gpu_device_ids=list(range(count)), polling=2,
                                    amd_temp_sensor=amd_temp, rocm_smi_path=smi_cmd)
        fc = make_bare_gpu_fc(config=cfg)
        amd_offsets = [0.0, -2.0, -5.0]
        offset = amd_offsets[amd_temp] if gpu_type != "nvidia" else 0.0
        for i in range(count):
            assert fc._get_nth_temp(i) == temperatures[i] + offset

    @pytest.mark.parametrize(
        "stdout, gpu_device_ids, amd_temp",
        [
            # Card key not found: gpu_device_ids=[1] but JSON only contains card0
            pytest.param('{"card0": {"Temperature (Sensor junction) (C)": "40.0"}}', [1], 0, id="card-not-found"),
            # Temp key not found: amd_temp=0 (junction) but card only has edge sensor
            pytest.param('{"card0": {"Temperature (Sensor edge) (C)": "38.0"}}', [0], 0, id="temp-key-not-found"),
            # Malformed JSON output from rocm-smi
            pytest.param("not valid json", [0], 0, id="malformed-json"),
        ],
    )
    def test_get_nth_temp_raises_on_amd_errors(self, mocker: MockerFixture, stdout: str, gpu_device_ids: List[int],
                                               amd_temp: int):
        """Negative unit test for GpuFc._get_nth_temp() method on AMD. It contains the following steps:
        - mock smfc.GpuFc._exec_smi (MagicMock returning a CompletedProcess with the parametrized stdout)
        - build a bare AMD GpuFc via make_bare_gpu_fc(config=...) for the parametrized gpu_device_ids/amd_temp
        - call fc._get_nth_temp(0) against the controlled rocm-smi output
        - ASSERT: ValueError is raised (missing card key, missing temperature sensor key, or malformed JSON)
        """
        cfg = create_gpu_config(gpu_type="amd", gpu_device_ids=gpu_device_ids, amd_temp_sensor=amd_temp, polling=2,
                                rocm_smi_path="/usr/bin/rocm-smi")
        fc = make_bare_gpu_fc(config=cfg)
        smi_result = subprocess.CompletedProcess([], returncode=0, stdout=stdout)
        mocker.patch("smfc.GpuFc._exec_smi", MagicMock(return_value=smi_result))
        with pytest.raises(ValueError):
            fc._get_nth_temp(0)

    def test_get_nth_temp_amd_smi_device_order(self, mocker: MockerFixture):
        """Positive unit test for GpuFc._get_nth_temp() method with amd-smi. It contains the following steps:
        - mock smfc.GpuFc._exec_smi (MagicMock returning a CompletedProcess with two GPUs)
        - build a bare AMD GpuFc via make_bare_gpu_fc(config=...) with gpu_device_ids=[1, 0] and both SMI paths
        - call fc._get_nth_temp() for both indices
        - ASSERT: the temperatures follow the order of gpu_device_ids, not the order of the output
        - ASSERT: amd-smi is executed once with `metric -t --json`, rocm-smi is not executed
        """
        f = "TestGpuFc.test_get_nth_temp_amd_smi_device_order"
        cfg = create_gpu_config(gpu_type="amd", gpu_device_ids=[1, 0], polling=2, amd_smi_path="/opt/smi",
                                rocm_smi_path="/usr/bin/rocm-smi")
        fc = make_bare_gpu_fc(config=cfg)
        stdout = _amd_smi_json({"value": 45, "unit": "C"}, {"value": 55, "unit": "C"})
        mock_exec = MagicMock(return_value=subprocess.CompletedProcess([], returncode=0, stdout=stdout, stderr=""))
        mocker.patch("smfc.GpuFc._exec_smi", mock_exec)
        assert [fc._get_nth_temp(0), fc._get_nth_temp(1)] == [55.0, 45.0], f"{f}: order"
        mock_exec.assert_called_once_with("/opt/smi", ["metric", "-t", "--json"])

    @pytest.mark.parametrize(
        "gpus, gpu_device_ids, amd_temp, expected",
        [
            pytest.param([AMD_SMI_MI300X], [0], 0, [58.0], id="mi300x-junction"),
            pytest.param([AMD_SMI_MI300X], [0], 1, None, id="mi300x-edge-na"),
            pytest.param([AMD_SMI_MI300X], [0], 2, [40.0], id="mi300x-memory"),
            pytest.param([AMD_SMI_DISCRETE, AMD_SMI_INTEGRATED], [0], 0, [38.0], id="discrete-only"),
            pytest.param([AMD_SMI_DISCRETE, AMD_SMI_INTEGRATED], [0, 1], 0, None, id="integrated-junction-na"),
            pytest.param([AMD_SMI_DISCRETE, AMD_SMI_INTEGRATED], [0, 1], 1, [28.0, 42.0], id="both-edge"),
        ],
    )
    def test_get_nth_temp_amd_smi_recorded_layouts(self, mocker: MockerFixture, gpus: List[dict],
                                                   gpu_device_ids: List[int], amd_temp: int, expected: List[float]):
        """Positive and negative unit test for GpuFc._get_nth_temp() method with amd-smi. It contains the following
        steps:
        - mock smfc.GpuFc._exec_smi (MagicMock returning the layout of recorded amd-smi outputs)
        - build a bare AMD GpuFc via make_bare_gpu_fc(config=...) for the parametrized GPUs and sensor
        - call fc._get_nth_temp() for each GPU
        - ASSERT: the temperatures of the selected sensor are returned, the extra sensors are ignored
        - ASSERT: ValueError is raised if a configured GPU does not have the selected sensor
        """
        f = "TestGpuFc.test_get_nth_temp_amd_smi_recorded_layouts"
        cfg = create_gpu_config(gpu_type="amd", gpu_device_ids=gpu_device_ids, amd_temp_sensor=amd_temp, polling=2,
                                amd_smi_path="/usr/bin/amd-smi")
        fc = make_bare_gpu_fc(config=cfg)
        stdout = json.dumps({"gpu_data": [{"gpu": i, "temperature": t} for i, t in enumerate(gpus)]})
        result = subprocess.CompletedProcess([], returncode=0, stdout=stdout, stderr="")
        mocker.patch("smfc.GpuFc._exec_smi", MagicMock(return_value=result))
        if expected is None:
            with pytest.raises(ValueError):
                fc._get_nth_temp(0)
        else:
            assert [fc._get_nth_temp(i) for i in range(len(gpu_device_ids))] == expected, f"{f}: temperatures"

    @pytest.mark.parametrize(
        "stdout, stderr, message",
        [
            pytest.param('{"gpu_data": [{"gpu": 0, "temperature": {"hotspot": "N/A"}}]}', "",
                         "No 'hotspot' temperature for gpu0", id="sensor-na"),
            pytest.param('{"gpu_data": [{"gpu": 0, "temperature": {"hotspot": {"value": "N/A"}}}]}', "",
                         "No 'hotspot' temperature for gpu0", id="value-na"),
            pytest.param('{"gpu_data": [{"gpu": 0, "temperature": {}}]}', "",
                         "No 'hotspot' temperature for gpu0", id="sensor-missing"),
            pytest.param('{"gpu_data": [{"gpu": 0, "temperature": "N/A"}]}', "",
                         "No 'hotspot' temperature for gpu0", id="temperature-na"),
            pytest.param('{"gpu_data": [{"gpu": 1, "temperature": {}}]}', "",
                         "gpu0 not found in amd-smi output", id="gpu-missing"),
            # ROCm 6.x writes a list without the "gpu_data" key.
            pytest.param('[{"gpu": 0, "temperature": {"hotspot": {"value": 45, "unit": "C"}}}]', "",
                         "ROCm 7.0 or newer is required", id="old-list-layout"),
            pytest.param("{}", "", "'gpu_data' is missing", id="no-gpu-data"),
            pytest.param('{"error": "No GPU found", "code": 21}', "", "amd-smi error: No GPU found", id="json-error"),
            # Without the amdgpu driver amd-smi writes its version to stdout and the reason to stderr.
            pytest.param("AMDSMI Tool: 26.2.2", "ERROR:root:Unable to get devices\nERROR:root:second line",
                         "(exit code 255): ERROR:root:Unable to get devices", id="no-driver"),
            pytest.param("", "", "no output", id="empty-output"),
        ],
    )
    def test_get_nth_temp_raises_on_amd_smi_errors(self, mocker: MockerFixture, stdout: str, stderr: str,
                                                   message: str):
        """Negative unit test for GpuFc._get_nth_temp() method with amd-smi. It contains the following steps:
        - mock smfc.GpuFc._exec_smi (MagicMock returning a CompletedProcess with the parametrized output)
        - build a bare AMD GpuFc via make_bare_gpu_fc(config=...) with amd_smi_path set
        - call fc._get_nth_temp(0)
        - ASSERT: ValueError is raised, so FanController.get_temp() applies the error_tolerance budget
        - ASSERT: the error message contains the parametrized text
        """
        f = "TestGpuFc.test_get_nth_temp_raises_on_amd_smi_errors"
        cfg = create_gpu_config(gpu_type="amd", gpu_device_ids=[0], polling=2, amd_smi_path="/usr/bin/amd-smi")
        fc = make_bare_gpu_fc(config=cfg)
        result = subprocess.CompletedProcess([], returncode=255, stdout=stdout, stderr=stderr)
        mocker.patch("smfc.GpuFc._exec_smi", MagicMock(return_value=result))
        with pytest.raises(ValueError) as cm:
            fc._get_nth_temp(0)
        assert message in str(cm.value), f"{f}: message: {cm.value}"

    @pytest.mark.parametrize(
        "smi_path, good, bad",
        [
            pytest.param({"amd_smi_path": "/usr/bin/amd-smi"},
                         '{"gpu_data": [{"gpu": 0, "temperature": {"hotspot": {"value": 45}}}, '
                         '{"gpu": 1, "temperature": {"hotspot": {"value": 50}}}]}',
                         '{"gpu_data": [{"gpu": 0, "temperature": {"hotspot": "N/A"}}, '
                         '{"gpu": 1, "temperature": {"hotspot": {"value": 90}}}]}', id="amd-smi"),
            pytest.param({"rocm_smi_path": "/usr/bin/rocm-smi"},
                         '{"card0": {"Temperature (Sensor junction) (C)": "45.0"}, '
                         '"card1": {"Temperature (Sensor junction) (C)": "50.0"}}', "not valid json", id="rocm-smi"),
        ],
    )
    def test_get_nth_temp_amd_drops_old_values(self, mocker: MockerFixture, smi_path: dict, good: str, bad: str):
        """Negative unit test for GpuFc._get_nth_temp() method on AMD. It contains the following steps:
        - mock smfc.GpuFc._exec_smi (MagicMock returning a good output first, then a bad output)
        - build a bare AMD GpuFc via make_bare_gpu_fc(config=...) with two GPUs
        - read both GPUs, expire the polling window, and read both GPUs again
        - ASSERT: the first poll returns the temperatures of both GPUs
        - ASSERT: in the second poll gpu0 raises ValueError
        - ASSERT: in the second poll gpu1 raises IndexError, its earlier temperature is not returned
        """
        f = "TestGpuFc.test_get_nth_temp_amd_drops_old_values"
        fc = make_bare_gpu_fc(config=create_gpu_config(gpu_type="amd", gpu_device_ids=[0, 1], polling=2, **smi_path))
        results = [subprocess.CompletedProcess([], returncode=0, stdout=s, stderr="") for s in (good, bad)]
        mocker.patch("smfc.GpuFc._exec_smi", MagicMock(side_effect=results))
        assert [fc._get_nth_temp(0), fc._get_nth_temp(1)] == [45.0, 50.0], f"{f}: first poll"
        fc.smi_called -= 10
        with pytest.raises(ValueError):
            fc._get_nth_temp(0)
        with pytest.raises(IndexError):
            fc._get_nth_temp(1)

    @pytest.mark.parametrize(
        "stdout, gpu_device_ids",
        [
            # nvidia-smi returns 2 temperature lines but gpu_device_ids requests index 2.
            pytest.param("40\n41\n", [0, 1, 2], id="3ids-2lines"),
            # nvidia-smi returns no lines at all (empty stdout).
            pytest.param("", [0], id="0ids-empty"),
            # nvidia-smi returns 1 line but config requests indices [0, 3] (driver dropped middle GPUs).
            pytest.param("42\n", [0, 3], id="2ids-1line-hotunplug"),
        ],
    )
    def test_get_nth_temp_raises_on_nvidia_partial_output(self, mocker: MockerFixture, stdout: str,
                                                         gpu_device_ids: List[int]):
        """Negative unit test for GpuFc._get_nth_temp() method on NVIDIA with partial nvidia-smi output. It contains the
        following steps:
        - mock smfc.GpuFc._exec_smi (MagicMock returning a CompletedProcess with truncated stdout — fewer temperature
          lines than max(gpu_device_ids) + 1, simulating a hot-unplugged GPU or driver fault)
        - build a bare NVIDIA GpuFc via make_bare_gpu_fc(config=...) for the parametrized gpu_device_ids
        - call fc._get_nth_temp(0) which triggers the per-device temperature collection loop
        - ASSERT: IndexError is raised when temp_list[gid] indexes past the end of the truncated output
        """
        cfg = create_gpu_config(gpu_type="nvidia", gpu_device_ids=gpu_device_ids, polling=2,
                                nvidia_smi_path="/usr/bin/nvidia-smi")
        fc = make_bare_gpu_fc(config=cfg)
        smi_result = subprocess.CompletedProcess([], returncode=0, stdout=stdout)
        mocker.patch("smfc.GpuFc._exec_smi", MagicMock(return_value=smi_result))
        with pytest.raises(IndexError):
            fc._get_nth_temp(0)

    def test_get_temp_tolerates_truncated_nvidia_output(self, mocker: MockerFixture):
        """Positive unit test for GpuFc.get_temp() method with truncated nvidia-smi output inside the
        error_tolerance budget. It contains the following steps:
        - build a 2-GPU NVIDIA GpuFc via build_gpu_fc with error_tolerance=2, whose constructor read 40C for
          both GPUs
        - mock smfc.GpuFc._exec_smi via mocker.patch returning one truncated poll (a single temperature line for
          two GPUs) followed by a complete one
        - call GpuFc.get_temp() twice, expiring the SMI rate limiter (smi_called) before each call
        - ASSERT: the truncated poll does not raise and both GPUs reuse their last known good 40C
        - ASSERT: one bad SMI call advances the counter of both GPUs by exactly 1 (they are read from the same
          batched call, so their counters move in lockstep)
        - ASSERT: the next, complete poll returns the fresh average and resets both counters
        """
        h = build_gpu_fc(mocker, gpu_type="nvidia", gpu_device_ids=[0, 1], error_tolerance=2)
        truncated = subprocess.CompletedProcess([], returncode=0, stdout="45\n")
        complete = subprocess.CompletedProcess([], returncode=0, stdout="45\n46\n")
        mocker.patch("smfc.GpuFc._exec_smi", MagicMock(side_effect=[truncated, complete]))
        h.fc.smi_called = 0
        assert h.fc.get_temp() == 40.0
        assert h.fc.last_per_device_temps == [40.0, 40.0]
        assert h.fc._temp_read_errors == [1, 1]
        h.fc.smi_called = 0
        assert h.fc.get_temp() == pytest.approx(45.5)
        assert h.fc._temp_read_errors == [0, 0]

    # pylint: enable=protected-access


# End.
