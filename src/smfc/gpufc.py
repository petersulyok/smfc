#
#   gpufc.py (C) 2020-2026, Peter Sulyok
#   smfc package: Supermicro fan control for Linux (home) servers.
#   smfc.GpuFc() class implementation.
#
import subprocess
import time
import json
from typing import List
from smfc.fancontroller import FanController
from smfc.ipmi import Ipmi
from smfc.log import Log
from smfc.config import GpuConfig, Config


# Timeout of a single `nvidia-smi`, `amd-smi` or `rocm-smi` execution (sec). A normal call ends in 0.1-3 seconds;
# without the NVIDIA persistence mode the driver starts at every `nvidia-smi` call, which takes a few seconds more.
# The timeout stops an SMI command that waits forever, so that it cannot stop the control loop.
SMI_TIMEOUT: int = 15


class GpuFc(FanController):
    """Class for GPU fan controller."""

    config: GpuConfig

    # GpuFc specific parameters.
    smi_called: float               # Timestamp when SMI command executed
    gpu_temperature: List[float]    # List of GPU temperatures

    def __init__(self, log: Log, ipmi: Ipmi, cfg: GpuConfig) -> None:
        """Initialize the GPU fan controller class and raise exception in case of invalid configuration.
        Args:
            log (Log): reference to a Log class instance
            ipmi (Ipmi): reference to an Ipmi class instance
            cfg (GpuConfig): GPU fan controller configuration
        Raises:
            ValueError: invalid configuration parameters
        """
        # Store config reference first (required by base class)
        self.config = cfg
        self.smi_called = 0
        self.hwmon_path = []  # GPU doesn't use hwmon_path, but base class expects it

        # Initialize FanController class.
        super().__init__(log, ipmi, cfg.section, len(cfg.gpu_device_ids))

        # Print configuration in CONFIG log level (or higher).
        if self.log.log_level >= Log.LOG_CONFIG:
            self.log.msg(Log.LOG_CONFIG, f"   gpu_type = {self.config.gpu_type}")
            self.log.msg(Log.LOG_CONFIG, f"   gpu_device_ids = {self.config.gpu_device_ids}")
            if self.config.gpu_type == "nvidia":
                self.log.msg(Log.LOG_CONFIG, f"   nvidia_smi_path = {self.config.nvidia_smi_path}")
            else:
                if self.config.amd_smi_path:
                    self.log.msg(Log.LOG_CONFIG, f"   amd_smi_path = {self.config.amd_smi_path}")
                else:
                    self.log.msg(Log.LOG_CONFIG, f"   rocm_smi_path = {self.config.rocm_smi_path}")
                self.log.msg(Log.LOG_CONFIG, f"   amd_temp_sensor = {self.config.amd_temp_sensor}")

    def _exec_smi(self, command_path: str, arguments: List[str]) -> subprocess.CompletedProcess:
        """Execute the SMI command (nvidia-smi, amd-smi or rocm-smi).
        Args:
            command_path (str): path to the SMI command
            arguments (List[str]): list of arguments of SMI command
        Returns:
            subprocess.CompletedProcess: result of the executed subprocess
        Raises:
            FileNotFoundError: command not found
            RuntimeError: the command did not finish within `SMI_TIMEOUT` seconds
        """
        r: subprocess.CompletedProcess  # Result of the executed process
        args: List[str] = []  # List of arguments

        # Execute command.
        args.append(command_path)
        args.extend(arguments)
        # May raise FileNotFoundError if command is not found.
        try:
            r = subprocess.run(args, check=False, capture_output=True, text=True, timeout=SMI_TIMEOUT)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"{command_path} timed out after {SMI_TIMEOUT} seconds: {' '.join(args)}") from e
        return r

    def _parse_amd_smi_temps(self, result: subprocess.CompletedProcess) -> List[float]:
        """Parse the output of `amd-smi metric -t --json` (ROCm 7.0 or newer).
        Args:
            result (subprocess.CompletedProcess): result of the executed command
        Returns:
            List[float]: temperatures in the order of `gpu_device_ids=`
        Raises:
            ValueError: invalid or unsupported output, missing GPU or missing temperature value
        """
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as e:
            # Without a usable driver or GPU `amd-smi` writes plain text, the reason is in stderr.
            lines = (result.stderr or result.stdout or "").strip().splitlines()
            reason = lines[0] if lines else "no output"
            raise ValueError(f"Failed to parse amd-smi JSON output (exit code {result.returncode}): {reason}") from e
        if isinstance(data, dict) and "error" in data:
            raise ValueError(f"amd-smi error: {data['error']}")
        gpu_data = data.get("gpu_data") if isinstance(data, dict) else None
        if not isinstance(gpu_data, list):
            raise ValueError("Unsupported amd-smi output: 'gpu_data' is missing "
                             "(ROCm 7.0 or newer is required, or use rocm_smi_path=)")
        entries = {entry.get("gpu"): entry for entry in gpu_data if isinstance(entry, dict)}
        sensor = Config.CV_AMD_SMI_TEMP_KEYS[self.config.amd_temp_sensor]
        temperatures: List[float] = []
        for gid in self.config.gpu_device_ids:
            if gid not in entries:
                raise ValueError(f"gpu{gid} not found in amd-smi output")
            # A sensor is a {"value": 45, "unit": "C"} object, or the "N/A" string if it is not available.
            sensors = entries[gid].get("temperature")
            reading = sensors.get(sensor) if isinstance(sensors, dict) else None
            value = reading.get("value") if isinstance(reading, dict) else None
            if not isinstance(value, (int, float)):
                raise ValueError(f"No '{sensor}' temperature for gpu{gid} in amd-smi output "
                                 "(try another amd_temp_sensor= value)")
            temperatures.append(float(value))
        return temperatures

    def _parse_rocm_smi_temps(self, result: subprocess.CompletedProcess) -> List[float]:
        """Parse the output of `rocm-smi -t --json`.
        Args:
            result (subprocess.CompletedProcess): result of the executed command
        Returns:
            List[float]: temperatures in the order of `gpu_device_ids=`
        Raises:
            ValueError: invalid output, missing GPU or missing temperature value
        """
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse rocm-smi JSON output: {e}") from e
        temp_key = Config.CV_AMD_TEMP_KEYS[self.config.amd_temp_sensor]
        temperatures: List[float] = []
        for gid in self.config.gpu_device_ids:
            card_key = f"card{gid}"
            if card_key not in data:
                raise ValueError(f"{card_key} not found in rocm-smi output")
            card_data = data[card_key]
            if temp_key not in card_data:
                raise ValueError(f"No temperature data found for {card_key}")
            temperatures.append(float(card_data[temp_key]))
        return temperatures

    def _get_nth_temp(self, index: int) -> float:
        """Get the temperature of the nth element in the GPU device list.
        Args:
            index (int): index in GPU device list
        Returns:
            float: temperature value
        Raises:
            FileNotFoundError:  file or command cannot be found
            RuntimeError:       the SMI command timed out
            ValueError:         invalid temperature value
            IndexError:         invalid index
        """
        current_time = time.monotonic()
        if (current_time - self.smi_called) >= self.config.polling:
            r: subprocess.CompletedProcess  # result of the executed process

            if self.config.gpu_type == "nvidia":
                nvidia_args = ["--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"]
                r = self._exec_smi(self.config.nvidia_smi_path, nvidia_args)
                self.smi_called = current_time
                temp_list = r.stdout.splitlines()
                self.gpu_temperature = []
                for gid in self.config.gpu_device_ids:
                    self.gpu_temperature.append(float(temp_list[gid]))
            elif self.config.amd_smi_path:
                r = self._exec_smi(self.config.amd_smi_path, ["metric", "-t", "--json"])
                self.smi_called = current_time
                # A failed parsing must not leave the earlier temperatures here for the other GPUs.
                self.gpu_temperature = []
                self.gpu_temperature = self._parse_amd_smi_temps(r)
            else:
                r = self._exec_smi(self.config.rocm_smi_path, ["-t", "--json"])
                self.smi_called = current_time
                self.gpu_temperature = []
                self.gpu_temperature = self._parse_rocm_smi_temps(r)

        return self.gpu_temperature[index]

    def device_names(self) -> List[str]:
        """Return per-GPU device labels (gpu<id> using configured gpu_device_ids)
        matching last_per_device_temps positionally."""
        return [f"gpu{gid}" for gid in self.config.gpu_device_ids]


# End.
