#!/usr/bin/env python3
#
#   test_fc_helpers.py (C) 2026, Peter Sulyok
#   Shared builders and assertions for FanController subclass unit tests.
#
#   The FanController subclasses (CpuFc, HdFc, NvmeFc, GpuFc) all share the same
#   base-class contract but differ in how they discover devices. These helpers
#   factor out the repeated "mock the discovery layer, construct, assert the base
#   attributes" boilerplate so each test module keeps only its device-specific
#   surface. One build_<controller>() per controller is added as the migration
#   rolls out; assert_fc_base_contract() and FcHarness are shared by all of them.
#
import json
import subprocess
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import pyudev
from mock import MagicMock
from pytest_mock import MockerFixture
from smfc import Log, Ipmi, CpuFc, HdFc, NvmeFc, GpuFc, NpuFc, PciFc
from smfc.fancontroller import FanController
from smfc.config import Config
from .test_config_builders import (create_cpu_config, create_hd_config, create_nvme_config, create_gpu_config,
                                   create_npu_config, create_pci_config)
from .test_fixtures import TestData
from .test_mocks import MockDevices, MockPciDevice, factory_mockdevice

# Config fields set on every FanController subclass; checked by assert_fc_base_contract().
BASE_CONFIG_FIELDS = ["ipmi_zone", "temp_calc", "steps", "sensitivity", "polling", "min_temp", "max_temp",
                      "min_level", "max_level", "smoothing", "error_tolerance"]


@dataclass
class FcHarness:
    """A constructed fan controller together with the test data and references used to build it."""
    fc: Any                 # the constructed controller (concrete subclass, e.g. NvmeFc)
    td: Optional[TestData]  # test data owning the temporary hwmon tree (None for GPU, which has no hwmon)
    cfg: Any                # the config the controller was built from
    log: Log                # the Log reference passed to the controller
    ipmi: Ipmi              # the Ipmi reference passed to the controller


def assert_fc_base_contract(fc: FanController, cfg: Any, *, count: int, expected: Dict[str, Any],
                            log: Optional[Log] = None, ipmi: Optional[Ipmi] = None,
                            has_hwmon: bool = True) -> None:
    """Assert the FanController base-class contract shared by every subclass.

    Args:
        fc (FanController): the constructed controller
        cfg (Any): the config object the controller was built from
        count (int): expected device count
        expected (Dict[str, Any]): expected values for the shared config fields (see BASE_CONFIG_FIELDS)
        log (Optional[Log]): if given, assert the controller kept this reference
        ipmi (Optional[Ipmi]): if given, assert the controller kept this reference
        has_hwmon (bool): assert a non-empty hwmon_path list (False for GPU which has no hwmon)
    """
    if log is not None:
        assert fc.log is log
    if ipmi is not None:
        assert fc.ipmi is ipmi
    assert fc.config is cfg
    assert fc.name == cfg.section
    assert fc.count == count
    for field, value in expected.items():
        assert getattr(fc.config, field) == value, field
    if has_hwmon:
        assert fc.hwmon_path


def build_cpu_fc(mocker: MockerFixture, td: TestData, *, count: int, temps: Optional[List[float]] = None,
                 **cfg_kwargs) -> FcHarness:
    """Build a fully-initialized CpuFc with the udev/hwmon discovery layer mocked.

    Args:
        mocker (MockerFixture): pytest-mock fixture
        td (TestData): test data instance owning the temporary hwmon tree
        count (int): number of CPU hwmon devices to materialize (0 => no devices discovered)
        temps (Optional[List[float]]): optional fixed per-device temperatures
        **cfg_kwargs: forwarded to create_cpu_config()
    Returns:
        FcHarness: the controller plus the references used to build it
    """
    td.create_cpu_data(count, temps)
    mocker.patch("builtins.print", MagicMock())
    dev_list = [f"DEV{i}" for i in range(count)]
    mocker.patch("pyudev.Context.list_devices", MagicMock(return_value=dev_list))
    mocker.patch("smfc.FanController.get_hwmon_path", MagicMock(side_effect=td.cpu_files))
    cfg = create_cpu_config(enabled=True, **cfg_kwargs)
    log = Log(Log.LOG_DEBUG, Log.LOG_STDOUT)
    ipmi = Ipmi.__new__(Ipmi)
    udevc = pyudev.Context.__new__(pyudev.Context)
    fc = CpuFc(log, udevc, ipmi, cfg)
    return FcHarness(fc=fc, td=td, cfg=cfg, log=log, ipmi=ipmi)


def build_nvme_fc(mocker: MockerFixture, td: TestData, *, count: int, temps: Optional[List[float]] = None,
                  names: Optional[List[str]] = None, hwmon: str = "files", **cfg_kwargs) -> FcHarness:
    """Build a fully-initialized NvmeFc with the udev/hwmon discovery layer mocked.

    Args:
        mocker (MockerFixture): pytest-mock fixture
        td (TestData): test data instance owning the temporary hwmon tree
        count (int): number of NVMe data devices to materialize
        temps (Optional[List[float]]): optional fixed per-device temperatures
        names (Optional[List[str]]): override the nvme_names list (default: the generated device names)
        hwmon (str): "files" wires get_hwmon_path to the generated files; "empty" returns "" (no hwmon)
        **cfg_kwargs: forwarded to create_nvme_config()
    Returns:
        FcHarness: the controller plus the references used to build it
    """
    td.create_nvme_data(count, temps)
    name_list = names if names is not None else td.nvme_name_list
    mocker.patch("builtins.print", MagicMock())
    mocker.patch.object(pyudev.Device, "__new__", new_callable=factory_mockdevice)
    mocker.patch("pyudev.Devices.from_device_file", MockDevices.from_device_file)
    hwmon_mock = MagicMock(return_value="") if hwmon == "empty" else MagicMock(side_effect=td.nvme_files)
    mocker.patch("smfc.FanController.get_hwmon_path", hwmon_mock)
    cfg = create_nvme_config(enabled=True, nvme_names=name_list, **cfg_kwargs)
    log = Log(Log.LOG_DEBUG, Log.LOG_STDOUT)
    ipmi = Ipmi.__new__(Ipmi)
    udevc = pyudev.Context.__new__(pyudev.Context)
    fc = NvmeFc(log, udevc, ipmi, cfg)
    return FcHarness(fc=fc, td=td, cfg=cfg, log=log, ipmi=ipmi)


def build_pci_fc(mocker: MockerFixture, td: TestData, *, count: int, temps: Optional[List[float]] = None,
                 hwmon_per_card: int = 1, pci_ids: Optional[List[str]] = None, addressing: str = "driver",
                 **cfg_kwargs) -> FcHarness:
    """Build a fully-initialized PciFc with the udev/hwmon discovery layer mocked.

    Args:
        mocker (MockerFixture): pytest-mock fixture
        td (TestData): test data instance owning the temporary hwmon tree
        count (int): number of PCI cards to materialize
        temps (Optional[List[float]]): optional fixed per-hwmon-device temperatures
        hwmon_per_card (int): number of hwmon devices per card (>1 emulates e.g. a SATA controller)
        pci_ids (Optional[List[str]]): per-card PCI_ID values (default: the same model for every card)
        addressing (str): which addressing parameter to fill: "driver", "id" or "address"
        **cfg_kwargs: forwarded to create_pci_config()
    Returns:
        FcHarness: the controller plus the references used to build it
    """
    td.create_pci_data(count, temps, hwmon_per_card)
    ids = pci_ids if pci_ids is not None else ["1D6A:07B1"] * count
    devices = [MockPciDevice(a, pci_id=i) for a, i in zip(td.pci_addresses, ids)]
    mocker.patch("builtins.print", MagicMock())
    mocker.patch("pyudev.Context.list_devices", MagicMock(return_value=devices))
    mocker.patch("smfc.pcifc.Devices.from_name", MagicMock(side_effect=devices))
    # One call per card, each returning that card's hwmon temperature files.
    per_card = [td.pci_files[i * hwmon_per_card:(i + 1) * hwmon_per_card] for i in range(count)]
    mocker.patch("smfc.FanController.get_hwmon_paths", MagicMock(side_effect=per_card))
    if addressing == "address":
        cfg_kwargs.setdefault("pci_address", list(td.pci_addresses))
    elif addressing == "id":
        cfg_kwargs.setdefault("pci_id", "1d6a:07b1")
    else:
        cfg_kwargs.setdefault("pci_driver", "atlantic")
    cfg = create_pci_config(enabled=True, **cfg_kwargs)
    log = Log(Log.LOG_DEBUG, Log.LOG_STDOUT)
    ipmi = Ipmi.__new__(Ipmi)
    udevc = pyudev.Context.__new__(pyudev.Context)
    fc = PciFc(log, udevc, ipmi, cfg)
    return FcHarness(fc=fc, td=td, cfg=cfg, log=log, ipmi=ipmi)


def make_bare_pci_fc(td: TestData) -> PciFc:
    """Build an uninitialized PciFc with only the attributes _get_nth_temp() needs (no udev/super().__init__)."""
    fc = PciFc.__new__(PciFc)
    fc.hwmon_path = td.pci_files
    fc.pci_devices = list(td.pci_addresses)
    fc.device_labels = list(td.pci_addresses)
    return fc


def build_hd_fc(mocker: MockerFixture, td: TestData, *, count: int, sudo: bool = False,
                temps: Optional[List[float]] = None, names: Optional[List[str]] = None, hwmon: str = "files",
                **cfg_kwargs) -> FcHarness:
    """Build a fully-initialized HdFc with the udev/hwmon discovery layer and smartctl mocked.

    Args:
        mocker (MockerFixture): pytest-mock fixture
        td (TestData): test data instance owning the temporary hwmon tree
        count (int): number of HD data devices to materialize
        sudo (bool): sudo flag passed to HdFc
        temps (Optional[List[float]]): optional fixed per-device temperatures
        names (Optional[List[str]]): override the hd_names list (default: the generated device names)
        hwmon (str): "files" wires get_hwmon_path to the generated files; "empty" returns "" (smartctl fallback)
        **cfg_kwargs: forwarded to create_hd_config() (e.g. smartctl_path, standby_guard_enabled, standby_hd_limit)
    Returns:
        FcHarness: the controller plus the references used to build it
    """
    td.create_hd_data(count, temps)
    name_list = names if names is not None else td.hd_name_list
    mocker.patch("builtins.print", MagicMock())
    mocker.patch.object(pyudev.Device, "__new__", new_callable=factory_mockdevice)
    mocker.patch("pyudev.Devices.from_device_file", MockDevices.from_device_file)
    mocker.patch("smfc.HdFc._exec_smartctl", MagicMock(return_value=subprocess.CompletedProcess([], returncode=0)))
    hwmon_mock = MagicMock(return_value="") if hwmon == "empty" else MagicMock(side_effect=td.hd_files)
    mocker.patch("smfc.FanController.get_hwmon_path", hwmon_mock)
    cfg = create_hd_config(enabled=True, hd_names=name_list, **cfg_kwargs)
    log = Log(Log.LOG_DEBUG, Log.LOG_STDOUT)
    ipmi = Ipmi.__new__(Ipmi)
    udevc = pyudev.Context.__new__(pyudev.Context)
    fc = HdFc(log, udevc, ipmi, cfg, sudo)
    return FcHarness(fc=fc, td=td, cfg=cfg, log=log, ipmi=ipmi)


def make_bare_hd_fc(*, config=None, smartctl_path: str = "/usr/sbin/smartctl", sudo: bool = False,
                    count: Optional[int] = None, hd_device_names: Optional[List[str]] = None,
                    hwmon_path: Optional[List[str]] = None, standby_array_states: Optional[List[bool]] = None,
                    log: Optional[Log] = None) -> HdFc:
    """Build an uninitialized HdFc with only the attributes the HD-specific methods need (no udev/super().__init__).

    Only the attributes passed are set; tests set any further attributes (e.g. standby_flag) themselves.
    """
    fc = HdFc.__new__(HdFc)
    fc.config = config if config is not None else create_hd_config(smartctl_path=smartctl_path)
    fc.sudo = sudo
    if count is not None:
        fc.count = count
    if hd_device_names is not None:
        fc.hd_device_names = hd_device_names
    if hwmon_path is not None:
        fc.hwmon_path = hwmon_path
    if standby_array_states is not None:
        fc.standby_array_states = standby_array_states
    if log is not None:
        fc.log = log
    return fc


def make_bare_nvme_fc(td: TestData) -> NvmeFc:
    """Build an uninitialized NvmeFc with only the attributes _get_nth_temp() needs (no udev/super().__init__)."""
    fc = NvmeFc.__new__(NvmeFc)
    fc.hwmon_path = td.nvme_files
    fc.nvme_device_names = td.nvme_name_list
    return fc


def build_gpu_fc(mocker: MockerFixture, *, gpu_type: str = "nvidia", gpu_device_ids: Optional[List[int]] = None,
                 **cfg_kwargs) -> FcHarness:
    """Build a fully-initialized GpuFc with _exec_smi() mocked (GPU has no udev/hwmon discovery).

    The base FanController.__init__ reads an initial temperature, so _exec_smi() is mocked to return a
    constant 40C reading per device in the format the configured gpu_type expects.

    Args:
        mocker (MockerFixture): pytest-mock fixture
        gpu_type (str): "nvidia" or "amd"
        gpu_device_ids (Optional[List[int]]): GPU device ids (default: the GPU config default ids)
        **cfg_kwargs: forwarded to create_gpu_config() (e.g. nvidia_smi_path, rocm_smi_path, amd_smi_path)
    Returns:
        FcHarness: the controller plus the references used to build it (td is None for GPU)
    """
    device_ids = gpu_device_ids if gpu_device_ids is not None else Config.parse_gpu_ids(Config.DV_GPU_DEVICE_IDS)
    mocker.patch("builtins.print", MagicMock())
    if gpu_type == "nvidia":
        stdout = "40\n" * len(device_ids)
    elif cfg_kwargs.get("amd_smi_path"):
        sensors = {"hotspot": {"value": 40, "unit": "C"}}
        stdout = json.dumps({"gpu_data": [{"gpu": gid, "temperature": sensors} for gid in device_ids]})
    else:
        stdout = json.dumps({f"card{gid}": {"Temperature (Sensor junction) (C)": "40.0"} for gid in device_ids})
    smi_result = subprocess.CompletedProcess([], returncode=0, stdout=stdout)
    mocker.patch("smfc.GpuFc._exec_smi", MagicMock(return_value=smi_result))
    cfg = create_gpu_config(enabled=True, gpu_type=gpu_type, gpu_device_ids=device_ids, **cfg_kwargs)
    log = Log(Log.LOG_DEBUG, Log.LOG_STDOUT)
    ipmi = Ipmi.__new__(Ipmi)
    fc = GpuFc(log, ipmi, cfg)
    return FcHarness(fc=fc, td=None, cfg=cfg, log=log, ipmi=ipmi)


def make_bare_gpu_fc(config=None) -> GpuFc:
    """Build an uninitialized GpuFc with no super().__init__(); sets config + smi_called when a config is given."""
    fc = GpuFc.__new__(GpuFc)
    if config is not None:
        fc.config = config
        fc.smi_called = 0
    return fc


# Real `npu-smi info -t temp -i <id>` output fragment (Atlas 300I Duo / 310P3): two chip lines plus the
# MCU block, which must NOT be parsed (different keys: T_LM75A/T_CORE_M/...).
NPU_SMI_TEMP_OUTPUT = """
        NPU ID                         : 7
        Chip Count                     : 2


        Temperature (C)                : 39
        Chip ID                        : 0


        Temperature (C)                : 38
        Chip ID                        : 1


        T_LM75A  (C)                   : 29
        T_LM75B  (C)                   : 35
        T_CORE_M (C)                   : 40
        T_CORE_S (C)                   : 39
        Chip Name                      : MCU

"""


def build_npu_fc(mocker: MockerFixture, *, npu_device_ids: Optional[List[int]] = None,
                 **cfg_kwargs) -> FcHarness:
    """Build a fully-initialized NpuFc with _exec_smi() mocked (NPU has no udev/hwmon discovery).

    The base FanController.__init__ reads an initial temperature, so _exec_smi() is mocked to return a
    constant two-chip card reading (39C/38C, hottest 39C) in the format `npu-smi info -t temp` produces.

    Args:
        mocker (MockerFixture): pytest-mock fixture
        npu_device_ids (Optional[List[int]]): NPU card ids (default: the NPU config default ids)
        **cfg_kwargs: forwarded to create_npu_config() (e.g. npu_smi_path)
    Returns:
        FcHarness: the controller plus the references used to build it (td is None for NPU)
    """
    device_ids = npu_device_ids if npu_device_ids is not None else Config.parse_npu_ids(Config.DV_NPU_DEVICE_IDS)
    mocker.patch("builtins.print", MagicMock())
    # _exec_smi() returns the command's stdout (a string); feed it the real npu-smi output format.
    mocker.patch("smfc.NpuFc._exec_smi", MagicMock(return_value=NPU_SMI_TEMP_OUTPUT))
    cfg = create_npu_config(enabled=True, npu_device_ids=device_ids, **cfg_kwargs)
    log = Log(Log.LOG_DEBUG, Log.LOG_STDOUT)
    ipmi = Ipmi.__new__(Ipmi)
    fc = NpuFc(log, ipmi, cfg)
    return FcHarness(fc=fc, td=None, cfg=cfg, log=log, ipmi=ipmi)


def make_bare_npu_fc(config=None) -> NpuFc:
    """Build an uninitialized NpuFc with no super().__init__(); sets config + smi_called when a config is given."""
    fc = NpuFc.__new__(NpuFc)
    if config is not None:
        fc.config = config
        fc.smi_called = 0
    return fc


# End.
