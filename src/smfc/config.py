#
#   config.py (C) 2020-2026, Peter Sulyok
#   smfc package: Supermicro fan control for Linux (home) servers.
#   smfc.Config() class implementation - centralized configuration parsing.
#
import re
from configparser import ConfigParser
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Tuple


class PlatformName(str, Enum):
    """Valid platform name values for the platform_name configuration parameter."""
    AUTO = "auto"
    GENERIC = "generic"
    GENERIC_X9 = "generic_x9"
    GENERIC_X14 = "generic_x14"
    X10QBI = "X10QBi"


@dataclass
class IpmiConfig:
    """Configuration for IPMI interface."""
    command: str            # Full path for ipmitool command
    fan_mode_delay: int     # Delay time after execution of IPMI set fan mode function (sec)
    fan_level_delay: int    # Delay time after execution of IPMI set fan level function (sec)
    remote_parameters: str  # Remote IPMI parameters (e.g. "-I lanplus -U ADMIN -P ADMIN -H 127.0.0.1")
    platform_name: str      # Platform name (from config or "auto" for auto-detection)
    enforce_fan_mode: bool  # Re-assert FULL fan mode if BMC drifts (default: True; False = exit on drift)
    exit_level: int         # Fan level applied to all configured zones at exit (0..100%, -1 = do not change)


@dataclass
class CpuConfig:
    """Configuration for CPU fan controller."""
    section: str            # Section name used for logging (e.g. "CPU", "CPU:1")
    enabled: bool           # Fan controller enabled
    ipmi_zone: List[int]    # IPMI zone(s) assigned to the controller
    temp_calc: int          # Temperature calculation method (0-min, 1-avg, 2-max)
    steps: int              # Discrete steps in temperatures and fan levels
    sensitivity: float      # Temperature change to activate fan controller (C)
    polling: float          # Polling interval to read temperature (sec)
    min_temp: float         # Minimum temperature value (C)
    max_temp: float         # Maximum temperature value (C)
    min_level: int          # Minimum fan level (0..100%)
    max_level: int          # Maximum fan level (0..100%)
    smoothing: int          # Moving average window size for temperature readings (1=disabled)
    error_tolerance: int    # Consecutive failed temperature reads tolerated per device (0=disabled)
    control_function: List[Tuple[int, int]] = field(default_factory=list)  # (T,L) breakpoints, empty = legacy


@dataclass
class HdConfig:
    """Configuration for HD fan controller."""
    section: str                # Section name used for logging (e.g. "HD", "HD:1")
    enabled: bool               # Fan controller enabled
    ipmi_zone: List[int]        # IPMI zone(s) assigned to the controller
    temp_calc: int              # Temperature calculation method (0-min, 1-avg, 2-max)
    steps: int                  # Discrete steps in temperatures and fan levels
    sensitivity: float          # Temperature change to activate fan controller (C)
    polling: float              # Polling interval to read temperature (sec)
    min_temp: float             # Minimum temperature value (C)
    max_temp: float             # Maximum temperature value (C)
    min_level: int              # Minimum fan level (0..100%)
    max_level: int              # Maximum fan level (0..100%)
    smoothing: int              # Moving average window size for temperature readings (1=disabled)
    error_tolerance: int        # Consecutive failed temperature reads tolerated per device (0=disabled)
    hd_names: List[str]         # Device names of the hard disks (e.g. '/dev/disk/by-id/...')
    smartctl_path: str          # Path for 'smartctl' command
    standby_guard_enabled: bool # Standby guard feature enabled
    standby_hd_limit: int       # Number of HDs in STANDBY state before the full array goes STANDBY
    control_function: List[Tuple[int, int]] = field(default_factory=list)  # (T,L) breakpoints, empty = legacy


@dataclass
class NvmeConfig:
    """Configuration for NVME fan controller."""
    section: str            # Section name used for logging (e.g. "NVME", "NVME:1")
    enabled: bool           # Fan controller enabled
    ipmi_zone: List[int]    # IPMI zone(s) assigned to the controller
    temp_calc: int          # Temperature calculation method (0-min, 1-avg, 2-max)
    steps: int              # Discrete steps in temperatures and fan levels
    sensitivity: float      # Temperature change to activate fan controller (C)
    polling: float          # Polling interval to read temperature (sec)
    min_temp: float         # Minimum temperature value (C)
    max_temp: float         # Maximum temperature value (C)
    min_level: int          # Minimum fan level (0..100%)
    max_level: int          # Maximum fan level (0..100%)
    smoothing: int          # Moving average window size for temperature readings (1=disabled)
    error_tolerance: int    # Consecutive failed temperature reads tolerated per device (0=disabled)
    nvme_names: List[str]   # Device names of the NVMe drives (e.g. '/dev/disk/by-id/...')
    control_function: List[Tuple[int, int]] = field(default_factory=list)  # (T,L) breakpoints, empty = legacy


@dataclass
class GpuConfig:
    """Configuration for GPU fan controller."""
    section: str                # Section name used for logging (e.g. "GPU", "GPU:1")
    enabled: bool               # Fan controller enabled
    ipmi_zone: List[int]        # IPMI zone(s) assigned to the controller
    temp_calc: int              # Temperature calculation method (0-min, 1-avg, 2-max)
    steps: int                  # Discrete steps in temperatures and fan levels
    sensitivity: float          # Temperature change to activate fan controller (C)
    polling: float              # Polling interval to read temperature (sec)
    min_temp: float             # Minimum temperature value (C)
    max_temp: float             # Maximum temperature value (C)
    min_level: int              # Minimum fan level (0..100%)
    max_level: int              # Maximum fan level (0..100%)
    smoothing: int              # Moving average window size for temperature readings (1=disabled)
    error_tolerance: int        # Consecutive failed temperature reads tolerated per device (0=disabled)
    gpu_type: str               # GPU type: 'nvidia' or 'amd'
    gpu_device_ids: List[int]   # GPU device IDs (indexes)
    nvidia_smi_path: str        # Path for 'nvidia-smi' command
    rocm_smi_path: str          # Path for 'rocm-smi' command (deprecated)
    amd_smi_path: str           # Path for 'amd-smi' command, empty = `rocm-smi` is used
    amd_temp_sensor: int        # AMD temperature sensor (0-junction, 1-edge, 2-memory)
    control_function: List[Tuple[int, int]] = field(default_factory=list)  # (T,L) breakpoints, empty = legacy


@dataclass
class NpuConfig:
    """Configuration for NPU (Ascend) fan controller."""
    section: str                # Section name used for logging (e.g. "NPU", "NPU:1")
    enabled: bool               # Fan controller enabled
    ipmi_zone: List[int]        # IPMI zone(s) assigned to the controller
    temp_calc: int              # Temperature calculation method (0-min, 1-avg, 2-max)
    steps: int                  # Discrete steps in temperatures and fan levels
    sensitivity: float          # Temperature change to activate fan controller (C)
    polling: float              # Polling interval to read temperature (sec)
    min_temp: float             # Minimum temperature value (C)
    max_temp: float             # Maximum temperature value (C)
    min_level: int              # Minimum fan level (0..100%)
    max_level: int              # Maximum fan level (0..100%)
    smoothing: int              # Moving average window size for temperature readings (1=disabled)
    error_tolerance: int        # Consecutive failed temperature reads tolerated per device (0=disabled)
    npu_device_ids: List[int]   # NPU card IDs (`-i` arguments of npu-smi)
    npu_smi_path: str           # Path for 'npu-smi' command
    control_function: List[Tuple[int, int]] = field(default_factory=list)  # (T,L) breakpoints, empty = legacy


@dataclass
class PciConfig:
    """Configuration for PCI fan controller."""
    section: str                # Section name used for logging (e.g. "PCI", "PCI:1")
    enabled: bool               # Fan controller enabled
    ipmi_zone: List[int]        # IPMI zone(s) assigned to the controller
    temp_calc: int              # Temperature calculation method (0-min, 1-avg, 2-max)
    steps: int                  # Discrete steps in temperatures and fan levels
    sensitivity: float          # Temperature change to activate fan controller (C)
    polling: float              # Polling interval to read temperature (sec)
    min_temp: float             # Minimum temperature value (C)
    max_temp: float             # Maximum temperature value (C)
    min_level: int              # Minimum fan level (0..100%)
    max_level: int              # Maximum fan level (0..100%)
    smoothing: int              # Moving average window size for temperature readings (1=disabled)
    error_tolerance: int        # Consecutive failed temperature reads tolerated per device (0=disabled)
    pci_address: List[str]      # PCI slot addresses of the cards (e.g. '0000:05:00.0')
    pci_id: str                 # PCI vendor:device ID of the card model (e.g. '1d6a:07b1')
    pci_driver: str             # PCI driver name serving the cards (e.g. 'atlantic')
    temp_sensor: List[int]      # HWMON sensor indexes to read (1 = temp1_input), unique, in the given order
    control_function: List[Tuple[int, int]] = field(default_factory=list)  # (T,L) breakpoints, empty = legacy
    hwmon_name: str = ""         # HWMON device name to read (empty = every HWMON device of the card)


@dataclass
class ConstConfig:
    """Configuration for CONST fan controller."""
    section: str            # Section name used for logging (e.g. "CONST", "CONST:1")
    enabled: bool           # Fan controller enabled
    ipmi_zone: List[int]    # IPMI zone(s) assigned to the controller
    polling: float          # Polling interval to check fan level (sec)
    level: int              # Constant fan level (0..100%)


@dataclass
class ExporterConfig:
    """Configuration for the smfc HTTP exporter (smfc-client IPC + Prometheus)."""
    enabled: bool           # Whether to start the HTTP exporter on Service.run()
    bind_address: str       # IP to bind to ("127.0.0.1", "0.0.0.0", LAN IP, or IPv6)
    port: int               # TCP port (1..65535)


class Config:
    """Centralized configuration class that parses the INI file and produces typed dataclass instances."""

    # Section names
    CS_IPMI: str = "Ipmi"       # [Ipmi] section name
    CS_CPU: str = "CPU"         # [CPU] section name
    CS_HD: str = "HD"           # [HD] section name
    CS_NVME: str = "NVME"       # [NVME] section name
    CS_GPU: str = "GPU"         # [GPU] section name
    CS_NPU: str = "NPU"         # [NPU] section name
    CS_PCI: str = "PCI"         # [PCI] section name
    CS_CONST: str = "CONST"     # [CONST] section name
    CS_EXPORTER: str = "Exporter"   # [Exporter] section name

    # Shared variable names (common across multiple controller types)
    CV_ENABLED: str = "enabled"             # Fan controller enabled flag
    CV_IPMI_ZONE: str = "ipmi_zone"         # IPMI zone(s) assigned to controller
    CV_TEMP_CALC: str = "temp_calc"         # Temperature calculation method
    CV_STEPS: str = "steps"                 # Discrete steps in temperatures and fan levels
    CV_SENSITIVITY: str = "sensitivity"     # Temperature change to activate fan controller
    CV_POLLING: str = "polling"             # Polling interval to read temperature
    CV_MIN_TEMP: str = "min_temp"           # Minimum temperature value
    CV_MAX_TEMP: str = "max_temp"           # Maximum temperature value
    CV_MIN_LEVEL: str = "min_level"         # Minimum fan level
    CV_MAX_LEVEL: str = "max_level"         # Maximum fan level
    CV_SMOOTHING: str = "smoothing"         # Moving average window size
    CV_ERROR_TOLERANCE: str = "error_tolerance"  # Consecutive failed temperature reads tolerated per device
    CV_CONTROL_FUNCTION: str = "control_function"  # User-defined T-L breakpoints (overrides min/max keys)

    # [Ipmi] section variable names
    CV_IPMI_COMMAND: str = "command"                        # Full path for ipmitool command
    CV_IPMI_FAN_MODE_DELAY: str = "fan_mode_delay"          # Delay after set fan mode
    CV_IPMI_FAN_LEVEL_DELAY: str = "fan_level_delay"        # Delay after set fan level
    CV_IPMI_REMOTE_PARAMETERS: str = "remote_parameters"    # Remote IPMI parameters
    CV_IPMI_PLATFORM_NAME: str = "platform_name"            # Platform name or "auto"
    CV_IPMI_ENFORCE_FAN_MODE: str = "enforce_fan_mode"      # Re-assert FULL on BMC drift
    CV_IPMI_EXIT_LEVEL: str = "exit_level"                  # Fan level applied at exit (-1 = do not change)

    # [HD] section variable names
    CV_HD_NAMES: str = "hd_names"                            # HD device names
    CV_HD_SMARTCTL_PATH: str = "smartctl_path"               # Path to smartctl command
    CV_HD_STANDBY_GUARD_ENABLED: str = "standby_guard_enabled"  # Enable standby guard
    CV_HD_STANDBY_HD_LIMIT: str = "standby_hd_limit"         # Standby HD limit

    # [NVME] section variable names
    CV_NVME_NAMES: str = "nvme_names"    # NVMe device names

    # [GPU] section variable names
    CV_GPU_TYPE: str = "gpu_type"                   # GPU type: 'nvidia' or 'amd'
    CV_GPU_IDS: str = "gpu_device_ids"              # GPU device IDs (indexes)
    CV_GPU_NVIDIA_SMI_PATH: str = "nvidia_smi_path" # Path to nvidia-smi command
    CV_GPU_ROCM_SMI_PATH: str = "rocm_smi_path"     # Path to rocm-smi command (deprecated)
    CV_GPU_AMD_SMI_PATH: str = "amd_smi_path"       # Path to amd-smi command
    CV_GPU_AMD_TEMP_SENSOR: str = "amd_temp_sensor" # AMD temperature sensor index

    # [NPU] section variable names
    CV_NPU_IDS: str = "npu_device_ids"              # NPU card IDs (npu-smi -i arguments)
    CV_NPU_SMI_PATH: str = "npu_smi_path"           # Path to npu-smi command

    # [PCI] section variable names
    CV_PCI_ADDRESS: str = "pci_address"         # PCI slot addresses of the cards
    CV_PCI_ID: str = "pci_id"                   # PCI vendor:device ID of the card model
    CV_PCI_DRIVER: str = "pci_driver"           # PCI driver name serving the cards
    CV_PCI_TEMP_SENSOR: str = "temp_sensor"     # HWMON sensor index(es) to read
    CV_PCI_HWMON_NAME: str = "hwmon_name"       # HWMON device name to read

    # AMD temperature sensor key names (for rocm-smi output parsing)
    CV_AMD_TEMP_JUNCTION: str = "Temperature (Sensor junction) (C)"
    CV_AMD_TEMP_EDGE: str = "Temperature (Sensor edge) (C)"
    CV_AMD_TEMP_MEMORY: str = "Temperature (Sensor memory) (C)"
    CV_AMD_TEMP_KEYS: tuple = (CV_AMD_TEMP_JUNCTION, CV_AMD_TEMP_EDGE, CV_AMD_TEMP_MEMORY)
    # AMD temperature sensor key names (for amd-smi output parsing), in the order of `amd_temp_sensor=`
    CV_AMD_SMI_TEMP_KEYS: tuple = ("hotspot", "edge", "mem")

    # [CONST] section variable names
    CV_CONST_LEVEL: str = "level"   # Constant fan level

    # [Exporter] section variable names
    CV_EXPORTER_ENABLED: str = "enabled"            # Enable HTTP exporter
    CV_EXPORTER_BIND_ADDRESS: str = "bind_address"  # IP to bind on
    CV_EXPORTER_PORT: str = "port"                  # TCP port

    # Constant values for temperature calculation
    CALC_MIN: int = 0   # Use minimum temperature
    CALC_AVG: int = 1   # Use average temperature
    CALC_MAX: int = 2   # Use maximum temperature

    # Constant values for IPMI fan zones (defaults)
    CPU_ZONE: int = 0   # Default CPU zone ID
    HD_ZONE: int = 1    # Default HD zone ID

    # Default values — [Ipmi] section
    DV_IPMI_COMMAND: str = "/usr/bin/ipmitool"
    DV_IPMI_FAN_MODE_DELAY: int = 10
    DV_IPMI_FAN_LEVEL_DELAY: int = 2
    DV_IPMI_REMOTE_PARAMETERS: str = ""
    DV_IPMI_PLATFORM_NAME: str = "auto"
    DV_IPMI_ENFORCE_FAN_MODE: bool = True
    DV_IPMI_EXIT_LEVEL: int = 100
    # Sentinel value of `exit_level=` meaning "do not change the fan levels at exit".
    EXIT_LEVEL_NONE: int = -1

    # Backward-compatible platform_name aliases (legacy value -> canonical value)
    PLATFORM_NAME_ALIASES: dict = {"genericx9": "generic_x9"}

    # Default values — [CPU] section
    DV_CPU_STEPS: int = 6
    DV_CPU_SENSITIVITY: float = 3.0
    DV_CPU_POLLING: float = 2.0
    DV_CPU_MIN_TEMP: float = 30.0
    DV_CPU_MAX_TEMP: float = 60.0
    DV_CPU_MIN_LEVEL: int = 35
    DV_CPU_MAX_LEVEL: int = 100
    DV_CPU_SMOOTHING: int = 1
    DV_CPU_ERROR_TOLERANCE: int = 3

    # Default values — [HD] section
    DV_HD_STEPS: int = 4
    DV_HD_SENSITIVITY: float = 2.0
    DV_HD_POLLING: float = 10.0
    DV_HD_MIN_TEMP: float = 32.0
    DV_HD_MAX_TEMP: float = 46.0
    DV_HD_MIN_LEVEL: int = 35
    DV_HD_MAX_LEVEL: int = 100
    DV_HD_SMOOTHING: int = 1
    DV_HD_ERROR_TOLERANCE: int = 3
    DV_HD_SMARTCTL_PATH: str = "/usr/sbin/smartctl"
    DV_HD_STANDBY_HD_LIMIT: int = 1

    # Default values — [NVME] section
    DV_NVME_STEPS: int = 4
    DV_NVME_SENSITIVITY: float = 2.0
    DV_NVME_POLLING: float = 2.0
    DV_NVME_MIN_TEMP: float = 35.0
    DV_NVME_MAX_TEMP: float = 70.0
    DV_NVME_MIN_LEVEL: int = 35
    DV_NVME_MAX_LEVEL: int = 100
    DV_NVME_SMOOTHING: int = 1
    DV_NVME_ERROR_TOLERANCE: int = 3

    # Default values — [GPU] section
    DV_GPU_TYPE: str = "nvidia"
    DV_GPU_STEPS: int = 5
    DV_GPU_SENSITIVITY: float = 2.0
    DV_GPU_POLLING: float = 2.0
    DV_GPU_MIN_TEMP: float = 40.0
    DV_GPU_MAX_TEMP: float = 70.0
    DV_GPU_MIN_LEVEL: int = 35
    DV_GPU_MAX_LEVEL: int = 100
    DV_GPU_SMOOTHING: int = 1
    DV_GPU_ERROR_TOLERANCE: int = 3
    DV_GPU_DEVICE_IDS: str = "0"
    DV_GPU_NVIDIA_SMI_PATH: str = "/usr/bin/nvidia-smi"
    DV_GPU_ROCM_SMI_PATH: str = "/usr/bin/rocm-smi"
    DV_GPU_AMD_TEMP_SENSOR: int = 0

    # Default values — [NPU] section
    DV_NPU_STEPS: int = 5
    DV_NPU_SENSITIVITY: float = 2.0
    DV_NPU_POLLING: float = 5.0
    DV_NPU_MIN_TEMP: float = 40.0
    DV_NPU_MAX_TEMP: float = 85.0
    DV_NPU_MIN_LEVEL: int = 35
    DV_NPU_MAX_LEVEL: int = 100
    DV_NPU_SMOOTHING: int = 1
    DV_NPU_ERROR_TOLERANCE: int = 3
    DV_NPU_DEVICE_IDS: str = "0"
    DV_NPU_SMI_PATH: str = "npu-smi"

    # Default values — [PCI] section
    DV_PCI_STEPS: int = 6
    DV_PCI_SENSITIVITY: float = 2.0
    DV_PCI_POLLING: float = 2.0
    DV_PCI_MIN_TEMP: float = 30.0
    DV_PCI_MAX_TEMP: float = 60.0
    DV_PCI_MIN_LEVEL: int = 35
    DV_PCI_MAX_LEVEL: int = 100
    DV_PCI_SMOOTHING: int = 1
    DV_PCI_ERROR_TOLERANCE: int = 3
    DV_PCI_TEMP_SENSOR: int = 1

    # Default values — [CONST] section
    DV_CONST_POLLING: float = 30.0
    DV_CONST_LEVEL: int = 50

    # Default values — [Exporter] section
    DV_EXPORTER_ENABLED: bool = False
    DV_EXPORTER_BIND_ADDRESS: str = "127.0.0.1"
    DV_EXPORTER_PORT: int = 9099

    # Parsed configuration dataclasses
    ipmi: IpmiConfig            # IPMI configuration
    cpu: List[CpuConfig]        # List of CPU fan controller configurations
    hd: List[HdConfig]          # List of HD fan controller configurations
    nvme: List[NvmeConfig]      # List of NVME fan controller configurations
    gpu: List[GpuConfig]        # List of GPU fan controller configurations
    npu: List[NpuConfig]        # List of NPU fan controller configurations
    pci: List[PciConfig]        # List of PCI fan controller configurations
    const: List[ConstConfig]    # List of CONST fan controller configurations
    exporter: ExporterConfig    # HTTP exporter configuration

    def __init__(self, path: str) -> None:
        """Initialize the Config class by reading and parsing the INI file.
        Args:
            path (str): path to the configuration file
        Raises:
            FileNotFoundError: configuration file not found
            ValueError: invalid configuration parameters
        """
        parser = ConfigParser()
        if not parser.read(path):
            raise FileNotFoundError(f"Cannot load configuration file: {path}")
        self.ipmi = self._parse_ipmi(parser)
        self.cpu = self._parse_cpu_sections(parser)
        self._validate_no_duplicate_zones(self.cpu)
        self.hd = self._parse_hd_sections(parser)
        self._validate_no_duplicate_zones(self.hd)
        self.nvme = self._parse_nvme_sections(parser)
        self._validate_no_duplicate_zones(self.nvme)
        self.gpu = self._parse_gpu_sections(parser)
        self._validate_no_duplicate_zones(self.gpu)
        self.npu = self._parse_npu_sections(parser)
        self._validate_no_duplicate_zones(self.npu)
        self.pci = self._parse_pci_sections(parser)
        self._validate_no_duplicate_zones(self.pci)
        self.const = self._parse_const_sections(parser)
        self._validate_no_duplicate_zones(self.const)
        self.exporter = self._parse_exporter(parser)

    @staticmethod
    def _get_sections(parser: ConfigParser, base_name: str) -> List[str]:
        """Collect [BASE], [BASE:0], [BASE:1] ... sections in order.
        Args:
            parser (ConfigParser): configuration parser
            base_name (str): base section name (e.g. "CPU", "HD")
        Returns:
            List[str]: list of section names in order
        """
        sections = []
        if parser.has_section(base_name):
            sections.append(base_name)
        prefix = f"{base_name}:"
        numbered = sorted(
            [s for s in parser.sections() if s.startswith(prefix) and s[len(prefix):].isdigit()],
            key=lambda s: int(s[len(prefix):])
        )
        sections.extend(numbered)
        return sections

    @staticmethod
    def _parse_int_list(value: str, param_name: str) -> List[int]:
        """Parse a comma- or space-separated string of IDs into a validated list of integers.
        Shared by the ipmi_zone=, gpu_device_ids= and npu_device_ids= parameters, which use the
        same syntax and the same [0..100] valid range.
        Args:
            value (str): the raw parameter value
            param_name (str): parameter name reported in the error message (e.g. "ipmi_zone")
        Returns:
            List[int]: list of parsed IDs
        Raises:
            ValueError: invalid ID string or value out of range
        """
        id_str = re.sub(" +", " ", value.strip())
        ids = [int(s) for s in id_str.split("," if "," in id_str else " ")]
        for i in ids:
            if i not in range(0, 101):
                raise ValueError(f"invalid value: {param_name}={value}.")
        return ids

    @classmethod
    def parse_ipmi_zones(cls, ipmi_zone: str) -> List[int]:
        """Parse a comma- or space-separated string of IPMI zone IDs into a validated list.
        Args:
            ipmi_zone (str): IPMI zone(s) string
        Returns:
            List[int]: list of zone IDs
        Raises:
            ValueError: invalid zone string or zone value out of range
        """
        return cls._parse_int_list(ipmi_zone, cls.CV_IPMI_ZONE)

    @staticmethod
    def parse_device_names(names_str: str) -> List[str]:
        """Parse a newline- or space-separated string of device names.
        Args:
            names_str (str): device names string
        Returns:
            List[str]: list of device names
        """
        if "\n" in names_str:
            return names_str.splitlines()
        return names_str.split()

    @classmethod
    def parse_control_function(cls, cf_str: str) -> List[Tuple[int, int]]:
        """Parse 'T1-L1, T2-L2, ...' into a validated list of (T, L) integer pairs.
        Args:
            cf_str (str): control_function string
        Returns:
            List[Tuple[int, int]]: validated breakpoints, strictly ascending in T
        Raises:
            ValueError: malformed input, out-of-range value, or non-ascending temperatures
        """
        s = re.sub(" +", " ", cf_str.strip())
        parts = [p.strip() for p in s.split("," if "," in s else " ") if p.strip()]
        if len(parts) < 2:
            raise ValueError(f"invalid value: {cls.CV_CONTROL_FUNCTION} needs >=2 points ({cf_str})")
        pairs: List[Tuple[int, int]] = []
        for p in parts:
            tl = p.split("-")
            if len(tl) != 2:
                raise ValueError(f"invalid value: malformed pair '{p}' in {cls.CV_CONTROL_FUNCTION}")
            try:
                t, lvl = int(tl[0].strip()), int(tl[1].strip())
            except ValueError as e:
                raise ValueError(f"invalid value: non-integer pair '{p}' in {cls.CV_CONTROL_FUNCTION}") from e
            if not 0 <= t <= 100:
                raise ValueError(f"invalid value: temperature {t} out of [0..100] in {cls.CV_CONTROL_FUNCTION}")
            if not 0 <= lvl <= 100:
                raise ValueError(f"invalid value: level {lvl} out of [0..100] in {cls.CV_CONTROL_FUNCTION}")
            pairs.append((t, lvl))
        for i in range(1, len(pairs)):
            if pairs[i][0] <= pairs[i - 1][0]:
                raise ValueError(f"invalid value: temperatures must be strictly ascending in {cls.CV_CONTROL_FUNCTION}")
        return pairs

    @classmethod
    def parse_gpu_ids(cls, gpu_id_str: str) -> List[int]:
        """Parse a comma- or space-separated string of GPU device IDs.
        Args:
            gpu_id_str (str): GPU device IDs string
        Returns:
            List[int]: list of GPU device IDs
        Raises:
            ValueError: invalid GPU ID string or value out of range
        """
        return cls._parse_int_list(gpu_id_str, cls.CV_GPU_IDS)

    @classmethod
    def parse_npu_ids(cls, npu_id_str: str) -> List[int]:
        """Parse a comma- or space-separated string of NPU card IDs.
        Args:
            npu_id_str (str): NPU card IDs string
        Returns:
            List[int]: list of NPU card IDs
        Raises:
            ValueError: invalid NPU ID string or value out of range
        """
        return cls._parse_int_list(npu_id_str, cls.CV_NPU_IDS)

    def _parse_ipmi(self, parser: ConfigParser) -> IpmiConfig:
        """Parse [Ipmi] section.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            IpmiConfig: parsed IPMI configuration
        Raises:
            ValueError: invalid configuration parameters or missing [Ipmi] section
        """
        s = self.CS_IPMI
        if s not in parser:
            raise ValueError(f"Missing mandatory [{s}] section in configuration file")
        fan_mode_delay = parser[s].getint(self.CV_IPMI_FAN_MODE_DELAY, fallback=self.DV_IPMI_FAN_MODE_DELAY)
        if fan_mode_delay < 0:
            raise ValueError(f"Negative {self.CV_IPMI_FAN_MODE_DELAY}= parameter ({fan_mode_delay})")
        fan_level_delay = parser[s].getint(self.CV_IPMI_FAN_LEVEL_DELAY, fallback=self.DV_IPMI_FAN_LEVEL_DELAY)
        if fan_level_delay < 0:
            raise ValueError(f"Negative {self.CV_IPMI_FAN_LEVEL_DELAY}= parameter ({fan_level_delay})")
        # Fan level applied to all configured zones at exit. -1 is a sentinel meaning "do not change the fans",
        # so the valid range is [-1, 100] rather than [0, 100] like the other level parameters.
        exit_level = parser[s].getint(self.CV_IPMI_EXIT_LEVEL, fallback=self.DV_IPMI_EXIT_LEVEL)
        if exit_level < self.EXIT_LEVEL_NONE or exit_level > 100:
            raise ValueError(f"Invalid {self.CV_IPMI_EXIT_LEVEL}= parameter ({exit_level}). Valid range is [-1,100].")
        # Normalize legacy platform_name values (e.g. 'genericx9' -> 'generic_x9') for backward compatibility.
        platform_name = parser[s].get(self.CV_IPMI_PLATFORM_NAME, fallback=self.DV_IPMI_PLATFORM_NAME)
        platform_name = self.PLATFORM_NAME_ALIASES.get(platform_name, platform_name)
        # Only the documented platform names are accepted; BMC product-name matching happens in 'auto' mode.
        try:
            PlatformName(platform_name)
        except ValueError as e:
            raise ValueError(f"[{s}] invalid value: {self.CV_IPMI_PLATFORM_NAME}={platform_name}.") from e
        return IpmiConfig(
            command=parser[s].get(self.CV_IPMI_COMMAND, self.DV_IPMI_COMMAND),
            fan_mode_delay=fan_mode_delay,
            fan_level_delay=fan_level_delay,
            remote_parameters=parser[s].get(self.CV_IPMI_REMOTE_PARAMETERS, fallback=self.DV_IPMI_REMOTE_PARAMETERS),
            platform_name=platform_name,
            enforce_fan_mode=parser[s].getboolean(self.CV_IPMI_ENFORCE_FAN_MODE,
                                                  fallback=self.DV_IPMI_ENFORCE_FAN_MODE),
            exit_level=exit_level,
        )

    def _parse_exporter(self, parser: ConfigParser) -> ExporterConfig:
        """Parse [Exporter] section. The section is optional; defaults are used when absent.

        Args:
            parser (ConfigParser): configuration parser

        Returns:
            ExporterConfig: parsed exporter configuration

        Raises:
            ValueError: invalid configuration parameters (e.g. port out of range)
        """
        s = self.CS_EXPORTER
        if s not in parser:
            return ExporterConfig(
                enabled=self.DV_EXPORTER_ENABLED,
                bind_address=self.DV_EXPORTER_BIND_ADDRESS,
                port=self.DV_EXPORTER_PORT,
            )
        enabled = parser[s].getboolean(self.CV_EXPORTER_ENABLED, fallback=self.DV_EXPORTER_ENABLED)
        bind_address = parser[s].get(self.CV_EXPORTER_BIND_ADDRESS, self.DV_EXPORTER_BIND_ADDRESS).strip()
        if not bind_address:
            raise ValueError(f"Empty {self.CV_EXPORTER_BIND_ADDRESS}= parameter")
        port = parser[s].getint(self.CV_EXPORTER_PORT, fallback=self.DV_EXPORTER_PORT)
        if not 1 <= port <= 65535:
            raise ValueError(f"Invalid {self.CV_EXPORTER_PORT}= parameter ({port}); must be in 1..65535")
        return ExporterConfig(enabled=enabled, bind_address=bind_address, port=port)

    def _read_control_function(self, parser: ConfigParser, section: str, steps: int) -> List[Tuple[int, int]]:
        """Read control_function from a section and the cross-field constraint with `steps`
        (interior digitalization requires t_n - t_1 - 1 >= steps). When control_function is defined,
        the legacy min/max keys are ignored (control_function takes precedence).
        Args:
            parser (ConfigParser): configuration parser
            section (str): section name
            steps (int): already-parsed steps value for the section
        Returns:
            List[Tuple[int, int]]: parsed breakpoints, or [] when control_function is absent
        Raises:
            ValueError: parse error or cross-field violation
        """
        raw = parser[section].get(self.CV_CONTROL_FUNCTION, fallback="").strip()
        if not raw:
            return []
        pairs = self.parse_control_function(raw)
        interior = pairs[-1][0] - pairs[0][0] - 1
        if interior < steps:
            raise ValueError(f"[{section}] invalid value: {self.CV_CONTROL_FUNCTION} interior width "
                             f"({interior}) < {self.CV_STEPS} ({steps})")
        return pairs

    def _parse_cpu_sections(self, parser: ConfigParser) -> List[CpuConfig]:
        """Parse [CPU], [CPU:0], [CPU:1] ... sections.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[CpuConfig]: list of parsed CPU configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_CPU):
            steps = parser[s].getint(self.CV_STEPS, fallback=self.DV_CPU_STEPS)
            cfg = CpuConfig(
                section=s,
                enabled=parser[s].getboolean(self.CV_ENABLED, fallback=False),
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.CPU_ZONE))),
                temp_calc=parser[s].getint(self.CV_TEMP_CALC, fallback=self.CALC_AVG),
                steps=steps,
                sensitivity=parser[s].getfloat(self.CV_SENSITIVITY, fallback=self.DV_CPU_SENSITIVITY),
                polling=parser[s].getfloat(self.CV_POLLING, fallback=self.DV_CPU_POLLING),
                min_temp=parser[s].getfloat(self.CV_MIN_TEMP, fallback=self.DV_CPU_MIN_TEMP),
                max_temp=parser[s].getfloat(self.CV_MAX_TEMP, fallback=self.DV_CPU_MAX_TEMP),
                min_level=parser[s].getint(self.CV_MIN_LEVEL, fallback=self.DV_CPU_MIN_LEVEL),
                max_level=parser[s].getint(self.CV_MAX_LEVEL, fallback=self.DV_CPU_MAX_LEVEL),
                smoothing=parser[s].getint(self.CV_SMOOTHING, fallback=self.DV_CPU_SMOOTHING),
                error_tolerance=parser[s].getint(self.CV_ERROR_TOLERANCE, fallback=self.DV_CPU_ERROR_TOLERANCE),
                control_function=self._read_control_function(parser, s, steps),
            )
            self._validate_fan_controller_config(cfg, s)
            result.append(cfg)
        return result

    def _parse_hd_sections(self, parser: ConfigParser) -> List[HdConfig]:
        """Parse [HD], [HD:0], [HD:1] ... sections.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[HdConfig]: list of parsed HD configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_HD):
            enabled = parser[s].getboolean(self.CV_ENABLED, fallback=False)
            hd_names_str = parser[s].get(self.CV_HD_NAMES, "")
            hd_names = self.parse_device_names(hd_names_str) if hd_names_str else []
            # Validate hd_names is specified when enabled
            if enabled and not hd_names:
                raise ValueError(f"[{s}] {self.CV_HD_NAMES} is not specified")
            for name in hd_names:
                if "nvme" in name.lower():
                    raise ValueError(f"NVMe drives are not allowed in [{s}], use [NVME] instead: '{name}'")
            smartctl_path = parser[s].get(self.CV_HD_SMARTCTL_PATH, self.DV_HD_SMARTCTL_PATH)
            if enabled and not smartctl_path.strip():
                raise ValueError(f"[{s}] {self.CV_HD_SMARTCTL_PATH} is empty")
            standby_guard_enabled = parser[s].getboolean(self.CV_HD_STANDBY_GUARD_ENABLED, fallback=False)
            standby_hd_limit = parser[s].getint(self.CV_HD_STANDBY_HD_LIMIT, fallback=self.DV_HD_STANDBY_HD_LIMIT)
            if standby_guard_enabled and standby_hd_limit < 0:
                raise ValueError(f"[{s}] {self.CV_HD_STANDBY_HD_LIMIT} < 0")
            steps = parser[s].getint(self.CV_STEPS, fallback=self.DV_HD_STEPS)
            cfg = HdConfig(
                section=s,
                enabled=enabled,
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.HD_ZONE))),
                temp_calc=parser[s].getint(self.CV_TEMP_CALC, fallback=self.CALC_AVG),
                steps=steps,
                sensitivity=parser[s].getfloat(self.CV_SENSITIVITY, fallback=self.DV_HD_SENSITIVITY),
                polling=parser[s].getfloat(self.CV_POLLING, fallback=self.DV_HD_POLLING),
                min_temp=parser[s].getfloat(self.CV_MIN_TEMP, fallback=self.DV_HD_MIN_TEMP),
                max_temp=parser[s].getfloat(self.CV_MAX_TEMP, fallback=self.DV_HD_MAX_TEMP),
                min_level=parser[s].getint(self.CV_MIN_LEVEL, fallback=self.DV_HD_MIN_LEVEL),
                max_level=parser[s].getint(self.CV_MAX_LEVEL, fallback=self.DV_HD_MAX_LEVEL),
                smoothing=parser[s].getint(self.CV_SMOOTHING, fallback=self.DV_HD_SMOOTHING),
                error_tolerance=parser[s].getint(self.CV_ERROR_TOLERANCE, fallback=self.DV_HD_ERROR_TOLERANCE),
                hd_names=hd_names,
                smartctl_path=smartctl_path,
                standby_guard_enabled=standby_guard_enabled,
                standby_hd_limit=standby_hd_limit,
                control_function=self._read_control_function(parser, s, steps),
            )
            self._validate_fan_controller_config(cfg, s)
            result.append(cfg)
        return result

    def _parse_nvme_sections(self, parser: ConfigParser) -> List[NvmeConfig]:
        """Parse [NVME], [NVME:0], [NVME:1] ... sections.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[NvmeConfig]: list of parsed NVME configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_NVME):
            enabled = parser[s].getboolean(self.CV_ENABLED, fallback=False)
            nvme_names_str = parser[s].get(self.CV_NVME_NAMES, "")
            nvme_names = self.parse_device_names(nvme_names_str) if nvme_names_str else []
            # Validate nvme_names is specified when enabled
            if enabled and not nvme_names:
                raise ValueError(f"[{s}] {self.CV_NVME_NAMES} is not specified")
            steps = parser[s].getint(self.CV_STEPS, fallback=self.DV_NVME_STEPS)
            cfg = NvmeConfig(
                section=s,
                enabled=enabled,
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.HD_ZONE))),
                temp_calc=parser[s].getint(self.CV_TEMP_CALC, fallback=self.CALC_AVG),
                steps=steps,
                sensitivity=parser[s].getfloat(self.CV_SENSITIVITY, fallback=self.DV_NVME_SENSITIVITY),
                polling=parser[s].getfloat(self.CV_POLLING, fallback=self.DV_NVME_POLLING),
                min_temp=parser[s].getfloat(self.CV_MIN_TEMP, fallback=self.DV_NVME_MIN_TEMP),
                max_temp=parser[s].getfloat(self.CV_MAX_TEMP, fallback=self.DV_NVME_MAX_TEMP),
                min_level=parser[s].getint(self.CV_MIN_LEVEL, fallback=self.DV_NVME_MIN_LEVEL),
                max_level=parser[s].getint(self.CV_MAX_LEVEL, fallback=self.DV_NVME_MAX_LEVEL),
                smoothing=parser[s].getint(self.CV_SMOOTHING, fallback=self.DV_NVME_SMOOTHING),
                error_tolerance=parser[s].getint(self.CV_ERROR_TOLERANCE, fallback=self.DV_NVME_ERROR_TOLERANCE),
                nvme_names=nvme_names,
                control_function=self._read_control_function(parser, s, steps),
            )
            self._validate_fan_controller_config(cfg, s)
            result.append(cfg)
        return result

    def _parse_gpu_sections(self, parser: ConfigParser) -> List[GpuConfig]:
        """Parse [GPU], [GPU:0], [GPU:1] ... sections.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[GpuConfig]: list of parsed GPU configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_GPU):
            gpu_type = parser[s].get(self.CV_GPU_TYPE, self.DV_GPU_TYPE).lower()
            if gpu_type not in ["nvidia", "amd"]:
                raise ValueError(f"[{s}] invalid value: {self.CV_GPU_TYPE}={gpu_type}.")
            enabled = parser[s].getboolean(self.CV_ENABLED, fallback=False)
            amd_temp_sensor = parser[s].getint(self.CV_GPU_AMD_TEMP_SENSOR, fallback=self.DV_GPU_AMD_TEMP_SENSOR)
            if gpu_type == "amd" and amd_temp_sensor not in range(0, 3):
                raise ValueError(f"[{s}] invalid value: {self.CV_GPU_AMD_TEMP_SENSOR}={amd_temp_sensor}.")
            gpu_device_ids = self.parse_gpu_ids(parser[s].get(self.CV_GPU_IDS, self.DV_GPU_DEVICE_IDS))
            nvidia_smi_path = parser[s].get(self.CV_GPU_NVIDIA_SMI_PATH, self.DV_GPU_NVIDIA_SMI_PATH)
            if enabled and gpu_type == "nvidia" and not nvidia_smi_path.strip():
                raise ValueError(f"[{s}] {self.CV_GPU_NVIDIA_SMI_PATH} is empty")
            rocm_smi_path = parser[s].get(self.CV_GPU_ROCM_SMI_PATH, self.DV_GPU_ROCM_SMI_PATH)
            # `amd-smi` is used if its parameter is specified, otherwise `rocm-smi`.
            amd_smi_path = parser[s].get(self.CV_GPU_AMD_SMI_PATH, "")
            use_amd_smi = self.CV_GPU_AMD_SMI_PATH in parser[s]
            if enabled and gpu_type == "amd" and use_amd_smi and not amd_smi_path.strip():
                raise ValueError(f"[{s}] {self.CV_GPU_AMD_SMI_PATH} is empty")
            if enabled and gpu_type == "amd" and not use_amd_smi and not rocm_smi_path.strip():
                raise ValueError(f"[{s}] {self.CV_GPU_ROCM_SMI_PATH} is empty")
            steps = parser[s].getint(self.CV_STEPS, fallback=self.DV_GPU_STEPS)
            cfg = GpuConfig(
                section=s,
                enabled=enabled,
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.HD_ZONE))),
                temp_calc=parser[s].getint(self.CV_TEMP_CALC, fallback=self.CALC_AVG),
                steps=steps,
                sensitivity=parser[s].getfloat(self.CV_SENSITIVITY, fallback=self.DV_GPU_SENSITIVITY),
                polling=parser[s].getfloat(self.CV_POLLING, fallback=self.DV_GPU_POLLING),
                min_temp=parser[s].getfloat(self.CV_MIN_TEMP, fallback=self.DV_GPU_MIN_TEMP),
                max_temp=parser[s].getfloat(self.CV_MAX_TEMP, fallback=self.DV_GPU_MAX_TEMP),
                min_level=parser[s].getint(self.CV_MIN_LEVEL, fallback=self.DV_GPU_MIN_LEVEL),
                max_level=parser[s].getint(self.CV_MAX_LEVEL, fallback=self.DV_GPU_MAX_LEVEL),
                smoothing=parser[s].getint(self.CV_SMOOTHING, fallback=self.DV_GPU_SMOOTHING),
                error_tolerance=parser[s].getint(self.CV_ERROR_TOLERANCE, fallback=self.DV_GPU_ERROR_TOLERANCE),
                gpu_type=gpu_type,
                gpu_device_ids=gpu_device_ids,
                nvidia_smi_path=nvidia_smi_path,
                rocm_smi_path=rocm_smi_path,
                amd_smi_path=amd_smi_path,
                amd_temp_sensor=amd_temp_sensor,
                control_function=self._read_control_function(parser, s, steps),
            )
            self._validate_fan_controller_config(cfg, s)
            result.append(cfg)
        return result

    def _parse_npu_sections(self, parser: ConfigParser) -> List[NpuConfig]:
        """Parse [NPU], [NPU:0], [NPU:1] ... sections.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[NpuConfig]: list of parsed NPU configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_NPU):
            enabled = parser[s].getboolean(self.CV_ENABLED, fallback=False)
            npu_device_ids = self.parse_npu_ids(parser[s].get(self.CV_NPU_IDS, self.DV_NPU_DEVICE_IDS))
            npu_smi_path = parser[s].get(self.CV_NPU_SMI_PATH, self.DV_NPU_SMI_PATH)
            if enabled and not npu_smi_path.strip():
                raise ValueError(f"[{s}] {self.CV_NPU_SMI_PATH} is empty")
            steps = parser[s].getint(self.CV_STEPS, fallback=self.DV_NPU_STEPS)
            cfg = NpuConfig(
                section=s,
                enabled=enabled,
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.HD_ZONE))),
                temp_calc=parser[s].getint(self.CV_TEMP_CALC, fallback=self.CALC_AVG),
                steps=steps,
                sensitivity=parser[s].getfloat(self.CV_SENSITIVITY, fallback=self.DV_NPU_SENSITIVITY),
                polling=parser[s].getfloat(self.CV_POLLING, fallback=self.DV_NPU_POLLING),
                min_temp=parser[s].getfloat(self.CV_MIN_TEMP, fallback=self.DV_NPU_MIN_TEMP),
                max_temp=parser[s].getfloat(self.CV_MAX_TEMP, fallback=self.DV_NPU_MAX_TEMP),
                min_level=parser[s].getint(self.CV_MIN_LEVEL, fallback=self.DV_NPU_MIN_LEVEL),
                max_level=parser[s].getint(self.CV_MAX_LEVEL, fallback=self.DV_NPU_MAX_LEVEL),
                smoothing=parser[s].getint(self.CV_SMOOTHING, fallback=self.DV_NPU_SMOOTHING),
                error_tolerance=parser[s].getint(self.CV_ERROR_TOLERANCE, fallback=self.DV_NPU_ERROR_TOLERANCE),
                npu_device_ids=npu_device_ids,
                npu_smi_path=npu_smi_path,
                control_function=self._read_control_function(parser, s, steps),
            )
            self._validate_fan_controller_config(cfg, s)
            result.append(cfg)
        return result

    # PCI slot address syntax: domain:bus:device.function (e.g. "0000:05:00.0").
    _PCI_ADDRESS_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]$")
    # PCI vendor:device ID syntax: four hexadecimal digits on each side (e.g. "1d6a:07b1").
    _PCI_ID_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{4}$")

    @classmethod
    def parse_pci_addresses(cls, value: str) -> List[str]:
        """Parse a comma- or space-separated string of PCI slot addresses. Duplicates are removed and the
        original order is kept, because a repeated address would get double weight in temp_calc.
        Args:
            value (str): the raw pci_address= parameter value
        Returns:
            List[str]: list of unique PCI slot addresses
        Raises:
            ValueError: malformed PCI slot address
        """
        text = re.sub(" +", " ", value.strip())
        items = [i.strip() for i in text.split("," if "," in text else " ") if i.strip()]
        result: List[str] = []
        for item in items:
            if not cls._PCI_ADDRESS_RE.match(item):
                raise ValueError(f"invalid value: {cls.CV_PCI_ADDRESS} ({item})")
            if item not in result:
                result.append(item)
        return result

    @classmethod
    def parse_temp_sensors(cls, value: str, section: str) -> List[int]:
        """Parse the comma- or space-separated temp_sensor= list of HWMON sensor indexes. Every index is read
        from every HWMON device of the section, so a duplicate would only count the same file twice: duplicates
        are removed and the first occurrence keeps its place.
        Args:
            value (str): the raw temp_sensor= parameter value
            section (str): section name for the error message
        Returns:
            List[int]: list of unique sensor indexes (each >= 1)
        Raises:
            ValueError: empty list, a non-integer item, or an index below 1
        """
        items = [item for item in re.split(r"[,\s]+", value.strip()) if item]
        if not items:
            raise ValueError(f"[{section}] empty {cls.CV_PCI_TEMP_SENSOR}= parameter")
        result: List[int] = []
        for item in items:
            try:
                sensor = int(item)
            except ValueError as e:
                raise ValueError(f"[{section}] invalid value: {cls.CV_PCI_TEMP_SENSOR} ({item})") from e
            if sensor < 1:
                raise ValueError(f"[{section}] invalid value: {cls.CV_PCI_TEMP_SENSOR} ({item}) < 1")
            if sensor not in result:
                result.append(sensor)
        return result

    def _parse_pci_sections(self, parser: ConfigParser) -> List[PciConfig]:
        """Parse [PCI], [PCI:0], [PCI:1] ... sections. Only the syntax and the ranges are checked here; the
        devices themselves are resolved later in PciFc.__init__() through the udev database.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[PciConfig]: list of parsed PCI configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_PCI):
            enabled = parser[s].getboolean(self.CV_ENABLED, fallback=False)
            address_str = parser[s].get(self.CV_PCI_ADDRESS, "").strip()
            pci_address = self.parse_pci_addresses(address_str) if address_str else []
            pci_id = parser[s].get(self.CV_PCI_ID, "").strip()
            pci_driver = parser[s].get(self.CV_PCI_DRIVER, "").strip()
            # Exactly one addressing parameter must be specified: each one selects a single kind of PCI
            # device on its own, so a second one could only widen the section to another kind.
            specified = [n for n, v in ((self.CV_PCI_ADDRESS, pci_address), (self.CV_PCI_ID, pci_id),
                                        (self.CV_PCI_DRIVER, pci_driver)) if v]
            if enabled:
                if not specified:
                    raise ValueError(f"[{s}] one of {self.CV_PCI_ADDRESS}, {self.CV_PCI_ID}, "
                                     f"{self.CV_PCI_DRIVER} must be specified")
                if len(specified) > 1:
                    raise ValueError(f"[{s}] only one of {self.CV_PCI_ADDRESS}, {self.CV_PCI_ID}, "
                                     f"{self.CV_PCI_DRIVER} can be specified ({', '.join(specified)})")
            if pci_id and not self._PCI_ID_RE.match(pci_id):
                raise ValueError(f"[{s}] invalid value: {self.CV_PCI_ID} ({pci_id})")
            temp_sensor = self.parse_temp_sensors(
                parser[s].get(self.CV_PCI_TEMP_SENSOR, str(self.DV_PCI_TEMP_SENSOR)), s)
            steps = parser[s].getint(self.CV_STEPS, fallback=self.DV_PCI_STEPS)
            cfg = PciConfig(
                section=s,
                enabled=enabled,
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.HD_ZONE))),
                temp_calc=parser[s].getint(self.CV_TEMP_CALC, fallback=self.CALC_MAX),
                steps=steps,
                sensitivity=parser[s].getfloat(self.CV_SENSITIVITY, fallback=self.DV_PCI_SENSITIVITY),
                polling=parser[s].getfloat(self.CV_POLLING, fallback=self.DV_PCI_POLLING),
                min_temp=parser[s].getfloat(self.CV_MIN_TEMP, fallback=self.DV_PCI_MIN_TEMP),
                max_temp=parser[s].getfloat(self.CV_MAX_TEMP, fallback=self.DV_PCI_MAX_TEMP),
                min_level=parser[s].getint(self.CV_MIN_LEVEL, fallback=self.DV_PCI_MIN_LEVEL),
                max_level=parser[s].getint(self.CV_MAX_LEVEL, fallback=self.DV_PCI_MAX_LEVEL),
                smoothing=parser[s].getint(self.CV_SMOOTHING, fallback=self.DV_PCI_SMOOTHING),
                error_tolerance=parser[s].getint(self.CV_ERROR_TOLERANCE, fallback=self.DV_PCI_ERROR_TOLERANCE),
                pci_address=pci_address,
                pci_id=pci_id,
                pci_driver=pci_driver,
                temp_sensor=temp_sensor,
                control_function=self._read_control_function(parser, s, steps),
                hwmon_name=parser[s].get(self.CV_PCI_HWMON_NAME, "").strip(),
            )
            self._validate_fan_controller_config(cfg, s)
            result.append(cfg)
        return result

    def _parse_const_sections(self, parser: ConfigParser) -> List[ConstConfig]:
        """Parse [CONST], [CONST:0], [CONST:1] ... sections.
        Args:
            parser (ConfigParser): configuration parser
        Returns:
            List[ConstConfig]: list of parsed CONST configurations
        Raises:
            ValueError: invalid configuration parameters
        """
        result = []
        for s in self._get_sections(parser, self.CS_CONST):
            polling = parser[s].getfloat(self.CV_POLLING, fallback=self.DV_CONST_POLLING)
            if polling < 0:
                raise ValueError(f"[{s}] {self.CV_POLLING} < 0")
            level = parser[s].getint(self.CV_CONST_LEVEL, fallback=self.DV_CONST_LEVEL)
            if level not in range(1, 101):
                raise ValueError(f"[{s}] invalid {self.CV_CONST_LEVEL}")
            result.append(ConstConfig(
                section=s,
                enabled=parser[s].getboolean(self.CV_ENABLED, fallback=False),
                ipmi_zone=self.parse_ipmi_zones(parser[s].get(self.CV_IPMI_ZONE, str(self.HD_ZONE))),
                polling=polling,
                level=level,
            ))
        return result

    @staticmethod
    def _validate_no_duplicate_zones(configs: list) -> None:
        """Validate that enabled instances of the same controller type do not share IPMI zones.
        Args:
            configs (list): list of parsed config dataclasses (e.g. CpuConfig, HdConfig)
        Raises:
            ValueError: two enabled instances share the same IPMI zone
        """
        zone_owners: dict = {}
        for cfg in configs:
            if not cfg.enabled:
                continue
            for zone in set(cfg.ipmi_zone):
                if zone in zone_owners:
                    raise ValueError(f"[{cfg.section}] IPMI zone {zone} is already used by [{zone_owners[zone]}]")
                zone_owners[zone] = cfg.section

    def _validate_fan_controller_config(self, cfg, section: str) -> None:
        """Validate common fan controller configuration parameters.
        Args:
            cfg: configuration dataclass (CpuConfig, HdConfig, NvmeConfig, or GpuConfig)
            section (str): section name for error messages
        Raises:
            ValueError: invalid configuration parameters
        """
        if cfg.temp_calc not in {self.CALC_MIN, self.CALC_AVG, self.CALC_MAX}:
            raise ValueError(f"[{section}] invalid value: {self.CV_TEMP_CALC} ({cfg.temp_calc}).")
        if cfg.steps <= 0:
            raise ValueError(f"[{section}] invalid value: {self.CV_STEPS} <= 0")
        if cfg.sensitivity <= 0:
            raise ValueError(f"[{section}] invalid value: {self.CV_SENSITIVITY} <= 0")
        if cfg.polling < 0:
            raise ValueError(f"[{section}] {self.CV_POLLING} < 0")
        # The legacy min/max keys are only used in legacy mode; they are ignored (and not validated)
        # when control_function is defined.
        if not cfg.control_function:
            if cfg.max_level > cfg.min_level and cfg.steps > cfg.max_level - cfg.min_level:
                raise ValueError(f"[{section}] invalid value: {self.CV_STEPS} > {self.CV_MAX_LEVEL} - "
                                 f"{self.CV_MIN_LEVEL}")
            if cfg.min_temp < 0:
                raise ValueError(f"[{section}] invalid value: {self.CV_MIN_TEMP} < 0")
            if cfg.max_temp > 200:
                raise ValueError(f"[{section}] invalid value: {self.CV_MAX_TEMP} > 200")
            if cfg.max_temp < cfg.min_temp:
                raise ValueError(f"[{section}] invalid value: {self.CV_MAX_TEMP} < {self.CV_MIN_TEMP}")
            if cfg.min_level < 0:
                raise ValueError(f"[{section}] invalid value: {self.CV_MIN_LEVEL} < 0")
            if cfg.max_level > 100:
                raise ValueError(f"[{section}] invalid value: {self.CV_MAX_LEVEL} > 100")
            if cfg.max_level < cfg.min_level:
                raise ValueError(f"[{section}] invalid value: {self.CV_MAX_LEVEL} < {self.CV_MIN_LEVEL}")
        if cfg.smoothing < 1:
            raise ValueError(f"[{section}] invalid value: {self.CV_SMOOTHING} < 1")
        if cfg.error_tolerance < 0:
            raise ValueError(f"[{section}] invalid value: {self.CV_ERROR_TOLERANCE} < 0")


# End.
