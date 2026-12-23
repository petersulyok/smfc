# smfc — Architecture

This document describes the internal structure and runtime behavior of `smfc`
(Supermicro fan control for Linux). It is aimed at contributors and advanced
users who want to understand *how* the service is built rather than *how to
use* it (which is what `README.md` covers).

> Scope: the implementation under `src/smfc/`. Helper scripts (`bin/`),
> packaging metadata (`debian/`, `pyproject.toml`), Docker artifacts, and the
> test suite are out of scope here.

---

## 1. High-level picture

`smfc` is a long-running `systemd` service that:

1. parses an INI configuration file,
2. talks to the BMC through `ipmitool` (locally or remote via LAN),
3. periodically reads temperatures from kernel HWMON files / `smartctl` /
   `nvidia-smi` / `amd-smi` / `rocm-smi`,
4. computes a fan duty-cycle (0..100%) using a user-defined piecewise-linear
   control function, and
5. writes the duty-cycle back to each configured IPMI zone via vendor-specific
   `ipmitool raw` commands.

The runtime is a single thread driven by a `time.sleep`-based main loop —
there is no `asyncio`, no worker pool, no IPC.

```mermaid
flowchart LR
    CFG([config file]) --> Config
    subgraph smfc[smfc service]
        Config --> Service
        Service --> FC[FanControllers]
        FC -- reads --> Sensors[HWMON / smartctl<br/>nvidia-smi / amd-smi / rocm-smi]
        FC --> Ipmi
        Service -.-> Log
        FC -.-> Log
        Ipmi -.-> Log
        Service -- cached state --> Snapshot[build_snapshot]
        Snapshot --> Exporter[Exporter\nHTTP server]
    end
    Ipmi --> IT[ipmitool] --> BMC --> Fans([fans])
    Exporter -- /snapshot --> Client[smfc-client]
    Exporter -- /metrics --> Prom([Prometheus])
    Client -- standalone path --> Ipmi
    Client -- standalone path --> FC
```

---

## 2. Source tree

```
src/smfc/
├── __init__.py           Public re-exports of all classes used in tests / API
├── cmd.py                main() entry point → Service().run()
├── service.py            Service — process lifecycle, main loop, arbitration
├── config.py             Config + per-controller dataclasses (typed view of INI)
├── log.py                Log — log-level/output routing (stdout/stderr/syslog)
├── ipmi.py               Ipmi — wraps ipmitool, owns Platform instance
├── platform.py           Platform ABC, ControlState/ControlStatus, FanMode enum, IpmiError
├── platform_factory.py   create_platform() — selects implementation by name/BMC
├── generic.py            GenericPlatform — X10/X11/X12/X13/H10-H13 IPMI raw
├── genericx9.py          GenericX9Platform — X9 IPMI raw (different opcodes)
├── genericx14.py         X14OpenBmcPlatform / X14AtenPlatform — the two X14/H14 BMC stacks,
│                        plus X14OpenBmcCmd, the raw command table of the OpenBMC stack
├── x10qbi.py             X10QBi — Nuvoton NCT7904D variant
├── fancontroller.py      FanController base (temperature-driven) + Protocol
├── cpufc.py              CpuFc — Intel coretemp / AMD k10temp source
├── hdfc.py               HdFc  — SATA/SAS HDD/SSD source (+ Standby Guard)
├── nvmefc.py             NvmeFc — NVMe HWMON source
├── gpufc.py              GpuFc  — Nvidia/AMD GPU source via SMI tools
├── npufc.py              NpuFc  — Ascend NPU source via npu-smi
├── pcifc.py              PciFc  — generic PCI device HWMON source (pyudev discovery)
├── constfc.py            ConstFc — constant-level controller (no temp source)
├── snapshot.py           build_snapshot() — serialize live service state to JSON
├── exporter.py           Exporter — HTTP server for /snapshot, /metrics, /healthz
└── client.py             smfc-client — one-shot status report (online or standalone)
```

Files installed but not part of the Python package:

| File                       | Purpose                                          |
|----------------------------|--------------------------------------------------|
| `config/smfc.conf`         | Default INI shipped with the package             |
| `config/smfc`              | `/etc/default/smfc` — environment for systemd    |
| `config/smfc.service`      | systemd unit                                     |
| `config/samples/*.conf`    | Example configurations                            |

---

## 3. Class diagram

```mermaid
classDiagram
    class Service {
        +Config config
        +Log log
        +Ipmi ipmi
        +Exporter exporter
        +controllers[]
        +applied_levels
        +shared_zones
        +start_time
        +last_fan_mode
        +last_control_held
        +last_control_detail
        +fan_mode_enforced_count
        +run()
    }
    class Config {
        +IpmiConfig ipmi
        +ExporterConfig exporter
        +CpuConfig[] cpu
        +HdConfig[] hd
        +NvmeConfig[] nvme
        +GpuConfig[] gpu
        +NpuConfig[] npu
        +PciConfig[] pci
        +ConstConfig[] const
    }
    class ExporterConfig {
        +enabled
        +bind_address
        +port
    }
    class Exporter {
        +start()
        +stop()
        +bound_address()
    }
    class Log
    class Ipmi {
        +Platform platform
        +set_fan_mode()
        +set_fan_level()
    }
    class Platform {
        <<abstract>>
        +start(zones) bool
        +check_fan_mode(zones) ControlStatus
        +end(zones, level)
    }
    class GenericPlatform
    class GenericX9Platform
    class X14OpenBmcPlatform
    class X14OpenBmcCmd {
        +read_manual(zone)
        +set_manual(zone, enabled)
        +read_failsafe(zone)
        +read_duty(zone)
        +write_duty(zone, level)
        +set_manual_all(enabled)
        +get_supported_modes()
    }
    class X14AtenPlatform
    class X10QBi

    class FanController {
        <<abstract>>
        +config
        +run()
        +get_temp()
    }
    class CpuFc
    class HdFc
    class NvmeFc
    class GpuFc
    class NpuFc
    class PciFc
    class ConstFc {
        +run()
    }

    Service o--> Config            : owns
    Service o--> Log               : owns
    Service o--> Ipmi              : owns
    Service o--> Exporter          : owns (optional)
    Service o--> "*" FanController : owns
    Service o--> "*" ConstFc       : owns
    Config o--> ExporterConfig     : owns
    Ipmi o--> Platform             : owns
    Platform <|-- GenericPlatform
    Platform <|-- GenericX9Platform
    Platform <|-- X14OpenBmcPlatform
    Platform <|-- X10QBi
    GenericPlatform <|-- X14AtenPlatform
    FanController <|-- CpuFc
    FanController <|-- HdFc
    FanController <|-- NvmeFc
    FanController <|-- GpuFc
    FanController <|-- NpuFc
    FanController <|-- PciFc
```

Key relationships:

- `Service` owns one `Config`, one `Log`, one `Ipmi`, and an ordered list of
  fan controllers (`controllers: List[Union[FanController, ConstFc]]`).
- `Ipmi` owns exactly one `Platform` instance, selected once at startup.
- Every fan controller carries a back-reference to its parsed config dataclass
  (typed via the `FanControllerConfig` Protocol for the temperature-driven
  ones).
- `ConstFc` is intentionally **not** a `FanController` subclass — it has no
  temperature source. It only duck-types the attributes `Service` needs:
  `name`, `config.ipmi_zone`, `last_level`, `last_temp`, `deferred_apply`,
  `run()`.

---

## 4. Configuration layer (`config.py`)

`Config.__init__(path)` is the single source of truth for "what does the user
want":

1. Reads the INI file via `configparser.ConfigParser`.
2. Builds an `IpmiConfig` dataclass from `[Ipmi]`.
3. For each controller family (`CPU`, `HD`, `NVME`, `GPU`, `NPU`, `PCI`, `CONST`) it scans
   the configuration for the base section (e.g. `[CPU]`) **plus** all numbered
   variants (`[CPU:0]`, `[CPU:1]`, …). Each section yields its own dataclass
   instance — this is how *multiple fan curves per controller type* are
   supported.
4. For each family, `_validate_no_duplicate_zones()` ensures that no two
   *enabled* instances of the same family share an IPMI zone (one CPU curve
   per zone, one HD curve per zone, …).

Parsed result on the `Config` object:

```python
config.ipmi   : IpmiConfig
config.cpu    : List[CpuConfig]
config.hd     : List[HdConfig]
config.nvme   : List[NvmeConfig]
config.gpu    : List[GpuConfig]
config.npu    : List[NpuConfig]
config.pci    : List[PciConfig]
config.const  : List[ConstConfig]
```

All defaults (`DV_*`) and string keys (`CV_*`, `CS_*`) live as class constants
on `Config` so the rest of the code never deals with raw INI strings.

Validation policy:

- *Range* checks happen here (e.g. `min_temp < max_temp`, `level ∈ [1..100]`,
  `temp_calc ∈ {0,1,2}`, `ipmi_zone ∈ [0..100]`, `polling ≥ 0`).
- *Existence/reachability* checks (device files, hwmon paths, external
  commands) happen later in `Service.check_dependencies()` and in each
  controller's constructor — i.e. after config parsing but before the main
  loop starts.

`parse_control_function()` handles the advanced `control_function=` syntax
(see §11.2). When the key is absent `_read_control_function()` returns an
empty list and `config.control_function` stays empty; `FanController.build_lut()`
then falls back to `create_legacy_lut()` and reads `min_temp` / `max_temp` /
`min_level` / `max_level` directly. When `control_function=` is present it takes
precedence; any `min_temp` / `max_temp` / `min_level` / `max_level` keys in the
same section are ignored (and not validated).

---

## 5. Logging (`log.py`)

`Log` is a thin layer over `print`/`syslog.syslog`. At construction it picks
one of three writer methods (`msg_to_stdout`, `msg_to_stderr`, `msg_to_syslog`)
and stores it as `self.msg` — so callers always use `log.msg(level, text)`
without conditionals.

Levels: `NONE=0`, `ERROR=1`, `CONFIG=2`, `INFO=3`, `DEBUG=4`.
A message is emitted only if `level <= self.log_level`.

---

## 6. IPMI + platform abstraction

### 6.1 `Ipmi` class

`Ipmi` is the only place that spawns `ipmitool`. It:

- waits up to `BMC_INIT_TIMEOUT = 180 s` for the BMC *and its fan subsystem*
  to become ready (5-second retry loop around `ipmitool sdr`) — covers the
  cold-boot race where the IPMI command interface answers before fan-level
  writes actually hold (see §6.4),
- parses `ipmitool bmc info` into `bmc_*` attributes,
- selects the appropriate `Platform` implementation,
- exposes `get_fan_mode`, `set_fan_mode`, `get_fan_level`,
  `set_fan_level`, `set_multiple_fan_levels` — all delegating to the
  `Platform`.

Fan levels crossing the `Platform` interface are always percent values (0-100%)
in both directions. The wire encoding is platform-internal: platforms using a
0-255 duty cycle scale (`GenericX9Platform`, `X10QBi`) convert on write and
convert back on read, so callers never see the raw BMC byte.

`Ipmi.set_fan_mode()` and the `set_*_fan_level(s)` calls sleep for
`fan_mode_delay` or `fan_level_delay` afterwards, giving the BMC and the fans time
to react before the next command. `Platform.start()` writes the fan mode directly,
so `Service` applies `fan_mode_delay` itself when `start()` reports that it wrote
one. Negative delays are rejected at startup.

### 6.2 Platform selection

```mermaid
flowchart TD
    A[config: platform_name] --> B{value == auto?}
    B -- yes --> C["use bmc_product_name<br/>(e.g. X14SPi-TF, X11SSL-F, X9DRi-F, X10QBi)"]
    B -- no --> D[use config value as-is]
    C --> F[create_platform name]
    D --> F
    F --> K{GENERIC_X14, or name<br/>startswith X14 / H14?}
    K -- yes --> P["probe BMC:<br/>raw 0x2e 0x04 0xcf 0xc2 0x00 0x00 0x01"]
    P -- "cf c2 00 &lt;flag&gt;" --> XOB[X14OpenBmcPlatform]
    P -- rsp=0xc1 --> XAT[X14AtenPlatform]
    P -- anything else --> ERR([fatal: stack undetermined])
    K -- no --> I{exact PlatformName enum match?}
    I -- GENERIC_X9 --> X9[GenericX9Platform]
    I -- X10QBI --> XQ[X10QBi]
    I -- GENERIC --> GP[GenericPlatform]
    I -- no match --> J{name startswith X10QBi?}
    J -- yes --> XQ
    J -- no --> H{name startswith X9?}
    H -- yes --> X9
    H -- no --> GP
```

`create_platform()` resolves the **X14/H14 family first**, because `generic_x14`
is no longer a one-to-one mapping to a class. The configuration value
`generic_x14` and the BMC product-name prefixes `X14` and `H14` all land in the
family, and a runtime probe then picks the concrete class.

Only after that does the factory try an exact match against the `PlatformName`
enum (this is how an explicit `platform_name=generic_x9` / `X10QBi` value is
honoured). When there is no exact match — the normal `auto` path, where the raw
BMC product name is passed in — it falls back to string-prefix matching: names
starting with `X10QBi` get the X10QBi platform, names starting with `X9` get the X9
platform, and everything else (X10, X11, X12, X13, H10-H13, …) gets the generic
platform. So `X10QBi` is auto-detected from the BMC product-name prefix, exactly
like X14/H14 and X9 — no explicit opt-in is required.

**Why the family needs a probe.** Supermicro's 14th generation ships two unrelated
BMC firmware stacks, and the split does not follow the board generation: most X14
boards run OpenBMC, but the SoC boards `X14SDW`/`X14SDV` run ATEN, while the H14
board `H14SHM` runs OpenBMC and every other H14 runs ATEN. The board name therefore
cannot decide which command set applies.

There is deliberately **no fallback branch** — no "try OpenBMC, fall back to ATEN",
and no treating an arbitrary error as ATEN. The two stacks share the `0x30 0x70 0x66`
layout (selector `0x00` reads a duty, `0x01` writes one), so a wrong guess is not
caught by the board rejecting the command; what differs is selector `0x02`, which is
per-zone manual mode on OpenBMC and a global bypass flag on ATEN. Guessing therefore
applies the wrong lever — taking over every zone where only one was meant, or none at
all. Only the completion code `0xC1` means ATEN, which is why `Ipmi._exec_ipmitool()`
raises `IpmiError` carrying the parsed code rather than flattening every failure into
one indistinguishable `RuntimeError`. Any other outcome is fatal.

The probe runs in the factory, not lazily inside the platform, for three reasons:
`Ipmi.__init__` calls the factory right after parsing `mc info`, so the BMC has just
been proven responsive; returning the correct *class* keeps `type(platform).__name__`
honest everywhere it is displayed (the `CONFIG` log line and `smfc-client`'s
`Platform :` line); and a lazy probe would need a `self._stack` guard in every
method.

### 6.3 Platform implementations

Each platform encodes vendor-specific `ipmitool raw` commands and zone/level
encodings:

| Platform               | Fan-level opcode                                | Notes                                                    |
|------------------------|-------------------------------------------------|----------------------------------------------------------|
| `GenericPlatform`      | `raw 0x30 0x70 0x66 0x01 zone level`            | Level in %, 0x00–0x64                                    |
| `GenericX9Platform`    | `raw 0x30 0x91 0x5a 0x03 reg duty`              | Zone → reg (0x10+zone), level × 255/100                  |
| `X14OpenBmcPlatform`   | `raw 0x30 0x70 0x66 0x01 zone level`            | Level in %, 0x00–0x64; clamped to ≥ 5%; per-zone manual mode via OEM `0x2e 0x04 0xcf 0xc2`, built by `X14OpenBmcCmd` (see [doc/X14H14_MANUAL_FANCONTROL.md](doc/X14H14_MANUAL_FANCONTROL.md), Part 3) |
| `X14AtenPlatform`      | `raw 0x30 0x70 0x66 0x01 zone level`            | Inherited from `GenericPlatform` unchanged — ATEN *is* the X9–X13 firmware line — but clamped to ≥ 5%; the lever is the global bypass flag `0x30 0x70 0x66 0x02 0x01` (Part 4) |
| `X10QBi`               | `raw 0x30 0x91 0x5c 0x03 reg duty` + TMFR setup| Nuvoton NCT7904D, zone → 0x10+zone, level × 255/100      |

The two platforms using the 0-255 duty cycle scale (`GenericX9Platform` and
`X10QBi`) also convert the value back to percent in `get_fan_level()`, because
the read command targets the very same register the write command sets. On the
X10QBi this is the `F1OV`-`F4OV` (*Fan Output Value*) register set of the Nuvoton
NCT7904D chip: bank 3, addresses `0x10`-`0x13`, 8-bit values, read/write while the
chip is in manual mode — see chapter 7.4.11 of the
[NCT7904D datasheet](https://www.nuvoton.com.cn/export/resource-files/en-us--Nuvoton_NCT7904D_Datasheet_V17.pdf).
On the X9 platform the same 0-255 scale is documented in the
[STH forum reference material](https://forums.servethehome.com/index.php?threads/supermicro-x9-x10-x11-fan-speed-control.10059/post-339801)
and confirmed on real hardware in [PR #117](https://github.com/petersulyok/smfc/pull/117).
Missing this conversion means the reported fan level is the raw BMC byte (e.g. 255%
instead of 100%), which is what `smfc-client` and the `CONST` fan controller consume.

`Platform` is not a pure interface: it carries the control policy that holds for
every Supermicro generation except X14 — *"smfc is in control when the BMC is in
FULL fan mode"* — as concrete `start()`, `check_fan_mode()`, `end()`,
`get_fan_mode()` and `set_fan_mode()` implementations. Only the fan-level commands
are abstract. Three methods make up the control contract:

- `start(zones) -> bool` acquires **and re-acquires** control and is idempotent, so
  drift recovery is simply calling it again. It returns `True` when it wrote the fan
  mode, which is how `Service` knows to apply `fan_mode_delay`.
- `check_fan_mode(zones) -> ControlStatus` answers *"am I still in the demanded
  state?"* — the platform, not `Service`, defines what is demanded. A BMC error is
  not propagated: it becomes `ControlState.LOST` with `confirmed=False`, so `Service`
  re-acquires without counting it as observed drift.
- `end(zones, level)` applies the exit level and restores the platform state.

`Service` caches both halves of the returned `ControlStatus`: the observed base fan
mode in `last_fan_mode`, and the verdict in `last_control_held` /
`last_control_detail`. On X14/H14 the two are unrelated, because the mode names the
curve the fans fall back to while the verdict is about the per-zone manual latch. A
reader of `/snapshot` or `/metrics` cannot derive one from the other, so both are
published, and `smfc-client` colours its fan mode line by the verdict.

The names on the wire are older than this split. `enforce_fan_mode=` shipped as a
configuration key and `smfc_fan_mode_enforced_total` shipped in 6.0.0, both before
control became platform-defined. They keep their names, because renaming them would
break configurations, dashboards and Prometheus history. Internally the same concept
is called *control*. The asymmetry is deliberate, not an oversight.

`start()` is called by `Service.run()` (after the pre-change state has been logged)
and again by `_check_fan_mode()` on every recovery; `end()` is called once at
shutdown via `Service.exit_func()`:

- `GenericPlatform` and `GenericX9Platform`: inherit everything. `start()` writes
  FULL fan mode only if the BMC is not in FULL already; `end()` writes the exit level.
- `X14OpenBmcPlatform`: an outlier (`ENFORCES_FULL_MODE = False`). Being in control
  means per-zone *manual mode* is latched, so `start()` latches it in the controlled
  zones via OEM command `0x2e 0x04 0xcf 0xc2` and reads the flag back, raising if a
  zone does not confirm. It never writes the base fan mode — that would clear manual
  mode on every zone, and the base mode is only the fallback curve. `end()` applies
  the exit level and then releases manual mode, restoring automatic BMC fan control.
  Zone numbering differs between the two command families (manual commands are
  1-based, duty commands 0-based); smfc zone IDs stay 0-based everywhere and
  `X14OpenBmcCmd` applies the +1 in the single place it builds the OEM commands.
  Duty writes are clamped to ≥ 5%: a manual write has no floor of its own, because the
  15% floor belongs to the automatic control a latched zone is no longer under.
  Three things it reads from the board rather than assuming:
  the zone count (probed once at `start()`), the supported base fan modes
  (`0x30 0x45 0x02`), and the per-zone failsafe flag, which `check_fan_mode()` reports
  as a lost control state because failsafe outranks manual mode and re-acquiring
  cannot clear it.
- `X14AtenPlatform`: the same `ENFORCES_FULL_MODE = False`, and the repository's only
  two-level platform hierarchy — it subclasses `GenericPlatform` and inherits its duty
  read and write **unchanged**, because ATEN *is* the firmware line Supermicro shipped
  through X9–X13. Only the lever differs: `start()` arms a single **global bypass flag**
  (`0x30 0x70 0x66 0x02 0x01`) that suspends the BMC's automatic control loop for every
  zone, and `end()` clears it. The base fan mode is never written here either — it
  persists across a BMC restart while the bypass does not, so a board left in Full Speed
  would come back at 100% with nothing to stop it.

  Two properties of that bypass shape the rest of the class. It is **write-only**, so
  `check_fan_mode()` has no flag to poll: it reads each zone's duty back and compares it
  against `accepted(level)`, a *set* rather than a single value, because ATEN firmware
  has two duty paths (an 8-bit PWM path that truncates, and one that stores the
  percentage exactly) and nothing readable says which is active — a single computed
  expectation would produce a permanent false "control lost" on one of them. And it is
  **global**, so a zone the user did not configure is bypassed too and sits frozen at its
  last duty; that hazard is documented in `README.md` rather than handled at runtime,
  since there is no reliable way to learn how many zones a board has and driving
  unconfigured zones would move fans nobody asked smfc to move. Duty writes are clamped
  to ≥ 5%: the percent path has no floor of its own, and a real 0% with the BMC's thermal
  loop suspended would leave nothing regulating the fans.
- `X10QBi`: overrides `start()` only to program the NCT7904D temperature-to-fan
  mapping registers (T1FMR–T10FMR) and PWM output mode (FOMC) before the inherited
  FULL-mode acquire. That chip setup also runs before each `set_fan_level` /
  `set_multiple_fan_levels` call, because the chip can drift back to SmartFan mode on
  its own; `end()` is inherited (the configuration persists until BMC restart).

### 6.3.1 External command timeouts

Every `subprocess.run()` that `smfc` makes carries a fixed `timeout=`. The
values are module constants, not configuration parameters: a timeout is a safety
limit against a command that never ends, not a control value, and a healthy call
stays far below it.

| Command | Constant | Value | Slowest healthy call |
|---|---|---|---|
| `ipmitool` | `ipmi.IPMITOOL_TIMEOUT` | 10 s | remote LAN session setup, slow `ipmitool sdr`: 5–10 s |
| `smartctl` | `hdfc.SMARTCTL_TIMEOUT` | 30 s | `smartctl -a` that starts a disk from standby: 10–20 s |
| `nvidia-smi`, `amd-smi`, `rocm-smi` | `gpufc.SMI_TIMEOUT` | 15 s | `nvidia-smi` without persistence mode (driver start): a few s |
| `npu-smi` | `npufc.NPU_SMI_TIMEOUT` | 15 s | under 1 s |

Without a timeout, one blocked call parks the whole control loop: the loop has
one thread, so no zone is polled, no level is written, and `_check_fan_mode()`
does not run. A wedged `/dev/ipmi0`, or a disk or HBA that does not answer
(a SATA link error, an `mpt3sas` controller reset), can cause this.

**Where a timeout goes.** `subprocess.TimeoutExpired` is not an `OSError` or a
`RuntimeError`, so each `_exec_*()` function converts it at the source:

- `ipmitool` → `IpmiError`. `check_fan_mode()` reports it as
  `LOST/confirmed=False`, and `Service.run()` logs it and retries on the next
  poll (see below).
- `smartctl`, `*-smi` → `RuntimeError`. In a temperature read, `get_temp()`
  hands it to `_reuse_last_temp()`, so it counts against `error_tolerance=`
  like any other read error. A timeout at startup, when no cached value exists,
  stops the service.
- `smartctl` in the Standby Guard → `run_standby_guard()` catches the
  `RuntimeError` (a timeout or a `sudo` error), logs it, and skips the rest of
  that run. `check_standby_state()` stores the new states only after all disks
  answered, so the array keeps its last known state and the next poll checks
  again.

**The `ipmitool` value.** It sits between two bounds. From below, it must clear
the slowest *legitimate* call, which is a remote LAN session setup
(`remote_parameters=`), not local KCS; a not-yet-ready BMC returns an error
promptly rather than hanging (§6.4), so slow-but-working is not the failure mode
being guarded. From above, the timeout is **per call**, and `exit_func()` makes
N+1 of them — one level write per zone, then the platform release — so the
worst-case shutdown is `(N+1) × timeout` against systemd's 90 s
`TimeoutStopSec`. Beyond ~15 s that would start defeating the release the
timeout exists to protect.

**The `smartctl` value.** `_get_nth_temp()` runs `smartctl -a` without
`-n standby`, so it can start a disk; 30 s clears that. The HD controller calls
`smartctl` once per disk, one after the other, so with a failed HBA the timeouts
add up: 8 disks can hold the loop for about 4 minutes.

**Limits.** `subprocess.run()` sends `SIGKILL` and then waits for the process. A
process that waits inside the kernel (`D` state, e.g. an `SG_IO` command to a
disk that does not answer) ends only when that kernel call returns, so the
timeout shortens the wait to the current command, not to the timeout value.
With `--sudo`, the signal reaches `sudo` and not the root `smartctl`, which can
stay after the timeout. Only a watchdog outside the process can bound these
cases.

Two other parts make a tripped `ipmitool` timeout survivable:

- **Fan level writes in the main loop are not fatal.** `Service.run()` wraps
  the controller pass in `except IpmiError`, logs, and continues to the next poll.
  Exiting would leave the fans wherever they happen to be with nothing regulating
  them — strictly worse than staying up and retrying, since the BMC may come back
  and `_check_fan_mode()` re-acquires control if it was lost. The handler is
  deliberately narrow: a controller fault (a vanished sensor) is not an IPMI
  problem and still terminates the service.
- **The readiness gate budget is wall-clock bounded too** (§6.4). Each `sdr`
  call can take up to `IPMITOOL_TIMEOUT`, so counting only the 5 s sleeps would
  let a slow BMC stretch a "180 s" budget into many minutes of startup. The
  budget is exhausted by whichever comes first, the step count or the elapsed
  wall clock — the step count is kept because the wall clock does not advance
  when `time.sleep()` is stubbed.

### 6.4 Cold-boot BMC readiness gate (`Ipmi._fan_sensors_ready`)

On a cold power-on the IPMI command interface comes up **well before** the fan
subsystem has settled. During that gap the BMC answers `ipmitool` commands
normally, yet silently forces every fan to 100% and ignores fan-level writes.
If `smfc` starts the control loop inside this window, a low-polling zone can
latch at 100% until its next poll — for the HD zone (`polling = 960 s`) that is
up to 16 minutes of full-speed fans. This was the original cold-boot bug the
gate fixes.

A cold power-on is the common trigger, but it is **not the only one**. The same
settling window opens after *any* event that re-initializes the BMC and its fan
subsystem: an explicit BMC cold reset (`ipmitool mc reset cold`), and — notably
— a change to **BIOS/BMC settings** (entering BIOS setup, altering fan-mode or
hardware-monitor options, or a BIOS/firmware update). In these cases the host
may already be running when the BMC restarts, so `smfc` can be restarted (or
started) with *no* OS-boot overlap to absorb the delay — the gate must then wait
out the full settling time on its own, which is why the 180 s budget is sized
for the worst-case ~102 s rather than the ~10–15 s tail seen on a normal boot.

**Measured timeline.** An `ipmitool mc reset cold` on an X11SCH-LN4F (which
resets only the BMC, host stays up — the same settling behavior as a cold boot,
minus the OS-boot overlap) exposes two distinct phases before the fans report
live data:

| Phase | Duration | `ipmitool sdr` | FAN rows |
|---|---|---|---|
| Command interface down | ~30 s | `rc != 0` (`Device or resource busy`) | — |
| Fan subsystem not settled | ~69 s | `rc = 0` | `no reading \| ns` |
| Settled | — | `rc = 0` | `1300–1500 RPM \| ok` |

Total ≈ 102 s of pure BMC settling. On a real power-on boot most of this
overlaps BIOS/POST/kernel/systemd startup, so by the time `smfc` runs the gate
typically only has to wait out the tail (~10–15 s observed).

**Observed across real triggers (X11SCH-LN4F).** Field testing confirmed why the
gate keys on the *state* column only: the sibling reading-column string tracks
whether the BMC genuinely re-initialized, not "boot vs reset", and even varies by
sensor type within one capture. The `ns` state is invariant across all of them.

| Trigger | BMC re-init? | Fan rows during window | Gate wait |
|---|---|---|---|
| Warm OS reboot | no (BMC stayed powered) | `disabled \| ns` | ~17 s |
| BIOS-change reboot | no (BMC stayed powered) | `disabled \| ns` | ~17 s |
| Full PSU-off cold start | **yes** | `no reading \| ns` (fans); `disabled \| ns` (other sensors) | ~12 s |
| `ipmitool mc reset cold` | yes | `no reading \| ns` | ~102 s |

A genuinely cold BMC reports fans as **`no reading`** (matching `mc reset cold`);
a host reboot that leaves the BMC powered reports **`disabled`** (sensor scanning
briefly suspended). Note that merely flipping a rear AC switch may *not* cold-start
the BMC — it runs on 5 V standby, so a brief cut can be absorbed by standby
capacitors, leaving the BMC (and its `FULL`/100% state) untouched; only a full PSU
power-down reliably re-initializes it. On every real boot the command interface was
already up when `smfc` started (no `rc != 0` phase — that only appears with an
in-band `mc reset cold`), and POST/boot absorbed most of the settling, so only a
~12–17 s tail remained. In every case the BMC came up already in `FULL` with both
zones at 100%, so the conditional startup set (§8.1) correctly skipped the redundant
write while the gate absorbed the remaining settling and zone levels applied without
a zone-1 clobber.

**Two-condition gate.** `Ipmi.__init__` (Check 3) loops until **both** hold,
sharing a single 180 s budget in 5 s steps:

```mermaid
flowchart TD
    A["_exec_ipmitool(['sdr'])"] --> B{raised RuntimeError<br/>containing 'ipmitool'?}
    B -- yes --> C[interface still down:<br/>sleep 5s, retry]
    C --> A
    B -- no --> D{"in_client?"}
    D -- yes --> OK([break: clients skip fan check])
    D -- no --> E{"_fan_sensors_ready(stdout)?"}
    E -- yes --> OK2([break: fan subsystem settled])
    E -- no --> F{budget exhausted?}
    F -- yes --> G([break: log 'still not ready, continuing'])
    F -- no --> H[sleep 5s, retry] --> A
```

- **(a) interface up** — `sdr` returns `rc = 0`. A non-zero rc raises
  `RuntimeError("ipmitool error …")`; the loop catches it (message contains
  `"ipmitool"`), sleeps, and retries — this is what rides out the ~30 s
  interface-down phase.
- **(b) fan subsystem settled** — `_fan_sensors_ready()` scans the `sdr`
  output for at least one fan sensor whose state column is **not** `ns`. A
  sensor counts as a fan when `FAN` appears anywhere in its name, so every
  board naming convention is covered (`FAN1`, `FANA`, `CPU_FAN1`, `SYS_FAN1`,
  `SYSFAN1`, `FAN_CPU1`); no other sensor of a Supermicro `sdr` list carries
  `FAN` in its name.

**Why read-only.** The gate never writes during the fragile window. A
write-readback probe would be self-defeating — writing a fan level mid-window
triggers the very 100% clobber it is trying to detect. A fixed sleep was
rejected as fragile (too short risks the bug, too long delays every boot). The
read-only `sdr` poll waits exactly as long as needed and no longer.

**Why the predicate is `state != "ns"`, not `state == "ok"`.** In ipmitool's
`lib/ipmi_sdr.c`, `ipmi_sdr_get_thresh_status()` returns `ns` **if and only
if** the sensor reading is invalid (`!s_reading_valid`). So the biconditional
holds: `ns` ⇔ no valid reading. Any other state — including the threshold
alarms `nc`/`cr`/`nr` (and their extended `lnc`/`unc`/`lcr`/`ucr`/`lnr`/`unr`
forms) — means the tachometer was actually read, i.e. the subsystem has
settled. A fan that boots straight into an alarm state must count as ready;
narrowing the check to `== "ok"` would re-hang on it until the timeout. The
sibling reading-column strings (`disabled`, `no reading`, `Not Readable`) are
never inspected — they always co-occur with `ns` and vary by board, trigger, and
even sensor type (on the same board a genuinely cold BMC shows `no reading` for
fans but `disabled` for other sensors, while a reboot that leaves the BMC powered
shows `disabled`), so keying on the state column keeps the gate board-agnostic.
At least one fan sensor is required so an unpopulated header that stays `ns`
forever cannot hold the gate open.

**Clients skip (b).** Read-only consumers (`smfc-client`) pass
`in_client=True` and a short `CLIENT_BMC_INIT_TIMEOUT = 5 s`: they never mutate
BMC state, so they must not block on a cold fan subsystem — they satisfy (a)
and return.

---

## 7. Fan controllers

### 7.1 Temperature-driven controllers — `FanController` base

`FanController` is **abstract by convention**: subclasses are responsible for
populating `self.config` *before* calling `super().__init__()` because the
base constructor immediately calls `get_temp()` to fail fast on a broken
sensor.

State on a `FanController`:

| Attribute        | Meaning                                                                |
|------------------|------------------------------------------------------------------------|
| `config`         | Typed config dataclass (CpuConfig / HdConfig / NvmeConfig / GpuConfig) |
| `name`           | Section name (e.g. `"CPU"`, `"HD:1"`) — used in log messages           |
| `count`          | Number of monitored devices                                            |
| `hwmon_path[]`   | One HWMON path per device, or `""` for fallback (smartctl)             |
| `temp_step`      | `(max_temp - min_temp) / steps` — legacy staircase tread width (C); kept for log output |
| `level_step`     | `(max_level - min_level) / steps` — legacy staircase tread height (%); kept for log output |
| `levels_lut`     | 101-element `List[int]` built by `build_lut()` at init; `levels_lut[T]` = fan level for temperature T°C |
| `last_time`      | Last poll timestamp (`time.monotonic`)                                 |
| `last_temp`      | Last smoothed temperature                                              |
| `last_level`     | Last requested fan level (0 = "no level set yet"); while `_level_dirty` is set, the BMC may not have applied it |
| `_temp_history`  | `deque(maxlen=smoothing)` — moving-average window                      |
| `_level_dirty`   | If True, the last fan level write did not complete, so `run()` writes the level again on every poll |
| `_temp_read_errors` | `List[int]` — consecutive failed temperature reads per device (see §7.1.4) |
| `_temp_read_errors_total` | `List[int]` — failed temperature reads per device since startup (never reset) |
| `deferred_apply` | If True, controller stores its desired level but doesn't talk to IPMI  |

#### 7.1.1 Subclass responsibilities

Each subclass only builds `self.hwmon_path[]` and (optionally) overrides
`_get_nth_temp(index)` and/or `callback_func()`:

| Subclass | Temperature source                                            | Notes                                                  |
|----------|---------------------------------------------------------------|--------------------------------------------------------|
| `CpuFc`  | `coretemp` (Intel) or `k10temp` (AMD) via udev → HWMON        | Multi-CPU systems: one entry per package               |
| `HdFc`   | Per-disk HWMON (`drivetemp`); empty path → `smartctl -a`      | Validates against NVMe device names; runs Standby Guard |
| `NvmeFc` | Per-device HWMON (NVMe driver)                                | Empty hwmon path is treated as a hard error            |
| `GpuFc`  | `nvidia-smi --query-gpu=temperature.gpu` or `amd-smi metric -t` / `rocm-smi -t` | Caches result for `polling` seconds across N indices    |
| `NpuFc`  | `npu-smi info -t temp -i <id>`, one call per card             | Hottest chip of each card; same per-`polling` caching   |
| `PciFc`  | Per-HWMON-device file of a PCI card, via udev                 | One entry per HWMON device, not per card; `temp_sensor=` selects the sensor index |

`HdFc` is the only subclass with a per-device fallback: SAS/SCSI disks have no
`drivetemp` entry, so their udev-discovered HWMON path comes back as `""`.
`HdFc._get_nth_temp` treats an empty path as a signal to invoke
`smartctl -a <dev>` and parses both SCSI (`Current Drive Temperature:`) and
ATA (`Temperature_Celsius` SMART attribute) output styles. A single `[HD]`
section can therefore mix SATA and SAS disks transparently.

#### 7.1.2 Control function

The mapping temperature → fan level is represented at runtime as a
101-element lookup table `levels_lut`, built once during `__init__` by
`FanController.build_lut(config)`. The index is the integer temperature in °C
(0–100); the value is the fan level in % (0–100).

Two configuration styles feed into the same LUT (see §11.2 for the full
algorithm):

- **Legacy** (`min_temp` / `max_temp` / `min_level` / `max_level`): produces a
  staircase of `steps + 1` equal-width treads via `create_legacy_lut()`.

  <img src="https://github.com/petersulyok/smfc/raw/main/doc/linear_control_function.png" align="center" width="500">

- **Advanced** (`control_function = T1-L1, T2-L2, …`): produces a
  piecewise-linear curve digitalized into `steps + 2` plateaus via
  `create_control_function()`.

  <img src="https://github.com/petersulyok/smfc/raw/main/doc/advanced_control_function.png" align="center" width="600">

In both plots, the dashed blue line is the continuous ideal that the user
configured and the solid red staircase is the digitalized output actually
written to the fan. The shape is the same in both cases — a staircase rising
from the minimum to the maximum fan level — only the underlying ideal differs
(single linear segment vs. arbitrary piecewise-linear curve).

At `CONFIG` log level, `print_temp_level_mapping()` logs the resulting
`levels_lut` as a plain list of temperature→level plateaus (consecutive
temperatures that share the same fan level). The same renderer is used for
both configuration styles (it reads only the LUT). Example for
`control_function = 35-35, 45-50, 50-70, 55-100` (`steps = 4`):

```
   Temperature to level mapping:
   T=[0..35]C -> L=35%
   T=[36..40]C -> L=39%
   T=[41..45]C -> L=47%
   T=[46..50]C -> L=62%
   T=[51..54]C -> L=85%
   T=[55..100]C -> L=100%
```

`run()` semantics, every iteration of the service main loop:

```mermaid
flowchart TD
    Start([FanController.run]) --> A{Δt ≥ polling?}
    A -- no --> Z1[/debug log: polling skipped/] --> E1([return])
    A -- yes --> B["callback_func()<br/>(HdFc: Standby Guard)"]
    B --> C["raw = get_temp()<br/>_temp_history.append(raw)<br/>current = mean(_temp_history)"]
    C --> S["stable = smoothing > 1, window full,<br/>max − min below sensitivity,<br/>same level for min and max"]
    S --> D{"_level_dirty or stable or<br/>|current − last_temp| ≥ sensitivity?"}
    D -- no --> E2([return: no change])
    D -- yes --> F["last_temp = current<br/>current_level = _lookup_level(current)"]
    F --> G{"_level_dirty or<br/>current_level != last_level?"}
    G -- no --> E3([return: level unchanged])
    G -- yes --> H["last_level = current_level<br/>_level_dirty = True"]
    H --> I{deferred_apply?}
    I -- yes --> K[_level_dirty = False] --> E4([return: desired level stored])
    I -- no --> J[set_fan_level via IPMI]
    J -- IpmiError --> X(["raise: _level_dirty stays True,<br/>Service.run() logs the error"])
    J -- ok --> L["_level_dirty = False<br/>log 'IPMI zone X: new level'"] --> E5([return])
```

#### 7.1.3 Reducing unnecessary fan-level changes

Two independent mechanisms in `run()` keep the fan steady against noisy
sensors. They act at different stages of the loop, so configuring both is
useful:

- **Smoothing** (`config.smoothing`). Each controller keeps a
  `deque(maxlen=smoothing)` of raw readings and feeds the deque's mean (not
  the latest sample) into the sensitivity check and the LUT lookup.
  `smoothing=1` (default) disables it; values of 3..5 are appropriate when a
  sensor briefly spikes (e.g. CPU load transients). Higher values trade
  responsiveness for stability.
- **Sensitivity threshold** (`config.sensitivity`). After smoothing, a level
  change is only considered when
  `|new_smoothed_temp - last_temp| ≥ sensitivity`. This is a symmetric
  deadband, not a hysteresis — the same threshold gates both heating and
  cooling transitions. Without it the staircase LUT would still trigger a
  fan-level change on every tread boundary crossing, even for thermally
  irrelevant fluctuations.
- **Stable window, an exception to the threshold** (`smoothing > 1` only).
  The smoothed temperature reaches a new stable value in small steps, and the
  last step can be smaller than `sensitivity`. The level would then stay one
  step below the level of the real temperature. So the sensitivity check is
  skipped when the window is full, `max - min < sensitivity`, and the minimum
  and the maximum sample give the same fan level. A single spike or a noisy
  sensor does not give such a window. A reading that jitters around a tread
  boundary gives two different levels, so the deadband stays active for it
  too.

The combination of smoothing (input side) and sensitivity (decision side) is
what makes the digitalized staircase output (§7.1.2) actually steady in
practice.

A failed fan level write bypasses the sensitivity threshold. `run()` stores `last_temp` and
`last_level` before it writes, so after an `IpmiError` the next poll would see
no change. `_level_dirty` is set before the write and cleared after it, so it
stays set when the write raises. While it is set, `run()` skips the
sensitivity check and the `current_level != last_level` check, and it writes
the level on every poll until a write completes. This also covers a lost
reply: the BMC applied the level, but `ipmitool` reported an error.

#### 7.1.4 Tolerating transient temperature read errors

A temperature read can fail transiently: the kernel's `drivetemp` driver
issues the SMART/ATA temperature command with a hard-coded 10 s timeout, and a
disk spinning up from STANDBY can exceed it, so `read()` on
`.../hwmon*/temp1_input` returns `EIO` for a second or two (issue #87).
Before 6.1.0 that single failed read propagated out of `run()` and stopped the
service with all fans at 100%.

`get_temp()` now wraps each per-device read and keeps a per-device counter of
**consecutive** failures in `_temp_read_errors[i]`. Per device, per call:

| Situation | Behavior |
|---|---|
| Read succeeds | Use the value; reset `_temp_read_errors[i] = 0` (the lifetime total is *not* reset). A non-zero streak logs one recovery line at INFO level, reporting the length of the streak that ended and the lifetime total. |
| Read fails, no cached value for `i` (i.e. the constructor's first read) | Re-raise — fatal, an unreadable device is a configuration error. |
| Read fails, streak ≤ `error_tolerance` | Log at ERROR level (streak, budget and lifetime total) and reuse `last_per_device_temps[i]`. |
| Read fails, streak > `error_tolerance` | Log at ERROR level (budget exhausted), then re-raise the original exception object, so `Service` sees the same type and message as before. |

Two counters are kept per device: `_temp_read_errors[i]` is the **consecutive**
streak that feeds the budget and is cleared by any successful read, while
`_temp_read_errors_total[i]` is the **monotonic lifetime** count of failed reads
since startup, which nothing resets. Both appear in every failure log line
(`… (device=…, 2/3, total=9): …`), so the journal shows at a glance whether a
disk fails once a week or once a minute.

The exceptions caught are `(OSError, ValueError, IndexError, RuntimeError)` —
`IOError` is an alias of `OSError` and `FileNotFoundError` is a subclass, so
both the HWMON and the `smartctl` / SMI branches are covered.

Consequences worth stating explicitly:

- The budget bounds *consecutive* failures. A sensor that fails every other
  poll never escalates: it is readable half the time, so the curve is still
  driven by real data.
- The aggregation (§7.1.5) runs over the mixed vector of fresh and reused
  values, so a stale reading on one device cannot mask a real thermal event on
  another.
- A reused value enters `_temp_history` like any other sample and produces a
  zero delta for that device, so a tolerated poll typically fails the
  sensitivity gate and generates no IPMI traffic at all.
- `error_tolerance` is a *count*, so the wall-clock grace differs per section:
  ≈6 s for `[CPU]` (`polling=2.0`) and ≈30 s for `[HD]` (`polling=10.0`).
- The `smfc-client` standalone path (`client.py:_safe_nth_temp_str()`) calls
  `_get_nth_temp()` directly and renders `ERROR` per device without touching
  the counters: it is a one-shot display read and must not corrupt the
  daemon's budget accounting.

#### 7.1.5 Aggregation across multiple devices

When `count > 1` (multiple CPUs, multiple disks, multiple GPUs or NPU
cards), `get_temp()` collects all per-device temperatures and reduces them
with one of:

- `CALC_MIN` — coolest sensor (rare; mostly for testing)
- `CALC_AVG` — average (default)
- `CALC_MAX` — hottest sensor (recommended for thermal safety)

### 7.2 Constant controller — `ConstFc`

`ConstFc` doesn't compute a level — its only job is to keep a configured fan
level applied to one or more zones. Its `run()`:

1. honors `polling` (default 30 s),
2. if `deferred_apply` is set, just stores `last_level = config.level` and
   returns (so the `Service` arbitrator can see it),
3. otherwise: for each owned zone, reads the current level and only writes if
   the BMC drifted from the configured value.

The "verify before write" pattern is important — it avoids spamming the BMC
once steady state is reached.

It does not save a write on every platform. Both X14/H14 stacks keep a zone's duty as
an 8-bit PWM value, `pwm = percent * 255 / 100`, and convert back when it is read,
truncating both divisions: a duty reads back exact at multiples of 20 and one percent
low elsewhere. So a configured `level=50` reads back as 49 and is rewritten on every
poll. That costs one `ipmitool` command and does not move the fans — the value written
is the value already in force — so it is accepted rather than worked around with a
tolerance that would also hide a real drift of one count.

---

## 8. Service lifecycle (`service.py`)

### 8.1 Startup

`Service.run()` is the only externally invoked entry point. Steps with their
exit codes on failure:

```mermaid
flowchart TD
    A[Parse CLI args] --> B["Register atexit<br/>+ SIGTERM handler"]
    B --> C[Construct Log]
    C -. "ValueError" .-> X5([exit 5])
    C --> D["Construct Config(path)"]
    D -. "file/value error" .-> X6([exit 6])
    D --> E[check_dependencies]
    E -. "missing tool/module" .-> X7([exit 7])
    E --> F["Construct Ipmi<br/>(wait BMC, pick Platform)"]
    F -. "init failure" .-> X8([exit 8])
    F --> G["platform.start(zones)<br/>acquire fan control"]
    G -. "cannot acquire" .-> X8
    G --> H[pyudev.Context]
    H -. "libudev error" .-> X9([exit 9])
    H --> I[Instantiate enabled fan controllers]
    I --> J{controllers empty?}
    J -- yes --> X10([exit 10])
    J -- no --> K["_check_shared_zones<br/>set deferred_apply flags"]
    K --> L["wait = min(polling) / 2"]
    L --> M([enter main loop])
```

Step **G** hands the acquire to the platform (§6.3), so what it does depends on the
board: most platforms set `FULL` fan mode **only if the BMC is not already in
FULL**, while `X14OpenBmcPlatform` latches per-zone manual mode and `X14AtenPlatform`
arms the global bypass flag — neither of them touches the fan mode. The readiness gate in `Ipmi.__init__` (§6.4) has by this point
waited out the settling window, so the state the platform reads is reliable — a
reported `FULL` is a stable `FULL`, not the transitional state that once justified
re-issuing the mode unconditionally. Skipping the redundant write avoids a needless
`fan_mode_delay` sleep (and the momentary fan blip some firmware produces when
`FULL` is re-latched on a running system); a lost control state is still caught
every iteration by `_check_fan_mode()`. On real X11SCH-LN4F reboots the BMC comes
up already in `FULL`, so this step routinely skips. A platform that cannot acquire
control at all — an X14 zone refusing the manual mode latch — raises here and
`smfc` exits with code 8.

Important: controller construction issues **no** IPMI fan writes — each
controller's `__init__` only calls `get_temp()` — so there is no inter-controller
delay (earlier versions slept `fan_level_delay` between constructors; that was
pure waste and was removed). Startup cost is instead dominated by `get_temp()`
itself, which on `HdFc` can fan out to many `smartctl` calls, so startup time
grows linearly with disk count.

### 8.2 Main loop

```python
while True:
    try:
        for fc in self.controllers:
            fc.run()
            if not fc.deferred_apply:                 # record non-deferred levels for the snapshot
                for zone in fc.config.ipmi_zone:
                    self.applied_levels[zone] = fc.last_level
        if self.shared_zones:
            self._apply_fan_levels()
    except IpmiError as e:                            # a BMC/ipmitool fault is not fatal (§6.3.1)
        self.log.msg(Log.LOG_ERROR, f"Fan level update failed: {e}")
    self._check_fan_mode()                            # re-acquire control on observed drift (§6.3)
    time.sleep(wait)
```

- `wait = min(polling)/2` — a Nyquist-style choice so the fastest controller
  is sampled at most one half-polling-interval late.
- Each `fc.run()` is internally rate-limited by its own `polling`, so the
  outer loop firing more often than a controller's `polling` is harmless.
- Only `IpmiError` is caught: a wedged BMC or an `ipmitool` timeout
  (§6.3.1) is logged and the iteration abandoned, never the service; a
  controller fault (a vanished sensor) still terminates as before.
- `_check_fan_mode()` runs every iteration regardless of the outcome above,
  so drift is re-acquired even on a tick where the level write failed.

### 8.3 Shutdown

`Service.exit_func` is registered with `atexit`. On process exit — including
most exceptions — it applies `[Ipmi] exit_level=` (default **100%**) to every
configured zone via `ipmi.platform.end(zones, level)`. This is intentionally
aggressive: a crashed `smfc` leaves the system noisy but cool, never silent
and hot. The function unregisters itself afterwards so a second exit path
doesn't reissue the IPMI commands.

CPython does not run `atexit` callbacks when the process is terminated by
SIGTERM, which is systemd's default `KillSignal=`, so `run()` also installs
`Service._sigterm_handler`. It raises `SystemExit`, which interrupts the
`time.sleep()` of the main loop and performs an ordinary interpreter shutdown,
so the `atexit` handler runs on `systemctl stop` too. SIGINT already behaves
that way through `KeyboardInterrupt`. Neither can help on SIGKILL or an OOM
kill — an `ExecStopPost=` drop-in in the systemd unit is the only cover there.

The fan mode is deliberately *not* changed here: `smfc` is already running in
FULL mode, so the extra `set_fan_mode()` would only add a `fan_mode_delay`
long sleep to every service stop. The zone list is resolved by the caller
(`Service._exit_zones`) from the fan controllers, falling back to a scan of
the configuration on early exits where no controller has been built yet — the
`Platform` instance is created before the controllers exist, so it cannot know
the configured zones itself.

`exit_level=-1` is a sentinel meaning *do not change the fan levels*: the zones stay
at the last applied level. The deprecated `-ne` command-line option maps onto it.

`Service.exit_func()` calls `platform.end(zones, level)` **unconditionally**, passing
`-1` straight through rather than branching on it, and `Platform.end()` writes the
level only when it is non-negative. The distinction matters because `end()` is not
only a level write: on both X14/H14 stacks it also releases the manual latch or the
global bypass, and a platform state that is never released leaves the fans frozen at
their last duty with **nothing regulating them** — a far worse outcome than any exit
level. Both X14/H14 classes also record in `start()` which zones they acquired, so the
release no longer depends on the zone list being resolvable during interpreter
shutdown.

Platforms differ in what `end()` does beyond the level write. `X14OpenBmcPlatform`
releases its OEM manual mode and `X14AtenPlatform` clears the global bypass, in both
cases *after* applying the level (releasing first would let the BMC overwrite it).
That restores automatic BMC fan control, so on these boards the exit level is a
**transition, not a resting state**: within about a second the BMC's own curve takes
over, and that curve regulates on CPU and system sensors only — drive temperatures are
not part of it. On the other platforms the BMC stays in FULL mode and the applied level
is the resting state.

---

## 9. Shared IPMI zone arbitration

This is the trickiest piece of the architecture and deserves its own section.

### 9.1 Why it exists

The user can point any combination of CPU/HD/NVME/GPU/NPU/PCI/CONST controllers at
any IPMI zone. If two *different* controller types end up writing to the
same zone, they would fight each other on every poll. The arbiter solves
this by enforcing one global rule per shared zone:

> **The highest desired level wins.**

This is correct from a thermal-safety perspective — the loudest cry for
cooling overrides quieter ones.

### 9.2 How it works

```mermaid
flowchart TD
    A[Startup: _check_shared_zones] --> B["For each fc whose zones<br/>intersect a shared zone:<br/>fc.deferred_apply = True"]
    B --> C[Main loop iteration]
    C --> D["Non-deferred fc.run()<br/>writes IPMI directly<br/>(fast path)"]
    C --> E["Deferred fc.run()<br/>updates last_level / last_temp only<br/>set_fan_level short-circuits"]
    D --> F{any shared zones?}
    E --> F
    F -- yes --> G["Service._apply_fan_levels()<br/>collect (name, zones, level, temp)<br/>compute zone → max(level)<br/>write changed zones to IPMI<br/>update applied_levels cache"]
    F -- no --> H[sleep wait]
    G --> H
```

### 9.3 Cache and logging

- `applied_levels: Dict[int, int]` caches what was last written per zone so
  the arbiter never re-issues an identical IPMI command. When a write raises
  `IpmiError`, the arbiter removes the zone from the cache and re-raises,
  because the BMC may or may not have applied the level. The next loop then
  writes the desired level of that zone again, even if it equals the level
  cached before the failed write. Deferred controllers never set
  `_level_dirty` (§7.1.3), so this cache rule handles the shared zones.
- `last_desired` caches the previous arbitration input, so at DEBUG level
  the arbiter only logs when the inputs change.
- When a zone has multiple contributors, the INFO log line names the
  *winner* and lists *losers* with their per-controller temperatures, which
  makes triage of "why is my zone louder than I expected" straightforward.

### 9.4 Multiple fan curves per controller family

A related but *opposite* feature: the user can define more than one
controller of the **same family** (e.g. `[HD]` + `[HD:1]`) to apply
different fan curves to different IPMI zones. Two HD curves with the same
parameters but different zone assignments would be pointless — the value is
in per-zone *tuning* (different disk sets, different airflow,
different temperature targets).

`Config._get_sections()` collects `[HD]`, `[HD:0]`, `[HD:1]`, … in numeric
order and produces one `HdConfig` per section. `Service.run()` then
instantiates one `HdFc` per enabled config.

Example: front backplane vs. rear cage on the same chassis, controlled
independently:

```ini
[HD]                    ; front backplane → zone 1
ipmi_zone   = 1
hd_names    = /dev/disk/by-id/ata-front-1 /dev/disk/by-id/ata-front-2
min_temp    = 32
max_temp    = 46

[HD:1]                  ; rear cage, hotter, less airflow → zone 2
ipmi_zone   = 2
hd_names    = /dev/disk/by-id/ata-rear-1 /dev/disk/by-id/ata-rear-2
min_temp    = 30
max_temp    = 42
sensitivity = 1.0
```

**Parse-time invariant**: `Config._validate_no_duplicate_zones()` rejects
two *enabled* sections of the same family that target the same zone:

```mermaid
flowchart TD
    A[Parse all sections of family X] --> B[For each enabled section]
    B --> C{Any of its zones<br/>already claimed by<br/>another enabled<br/>section in this family?}
    C -- no --> D[Claim zones, continue]
    C -- yes --> E([ValueError: zone N is<br/>already used by section M])
    D --> B
```

The rule is *deliberately strict*: there is no arbitration logic for
same-family clashes, so two HD curves are not allowed to fight over one
zone. The rule does not apply across families (that is what §9.1–9.3 are
for), and it does not apply to *disabled* sections.

---

## 10. Exporter and smfc-client

### 10.1 Snapshot (`snapshot.py`)

`build_snapshot(service)` is the single serialization point for live service
state. It is called by two consumers:

- the HTTP exporter's `/snapshot` handler (on every GET request), and
- the `/metrics` handler (indirectly via `render_prometheus`).

The function reads **only already-cached attributes** on the `Service`,
its `controllers` list, and the `Ipmi` instance. It issues no subprocesses
(`ipmitool`, `smartctl`, `*-smi`) and holds no lock — this is intentional:
the GIL plus Python's reference-counting make attribute reads from a daemon
thread safe against the main loop without an explicit mutex. The price is that
a snapshot might capture state from two different loop iterations when taken
exactly at a boundary, but the resulting "stale by one tick" inaccuracy is
acceptable for a monitoring tool.

Top-level snapshot keys:

| Key | Type | Description |
|---|---|---|
| `version` | `int` | Schema version (`SNAPSHOT_SCHEMA_VERSION = 1`) |
| `generated_at` | `float` | Unix timestamp when the snapshot was taken |
| `smfc_version` | `str` | Installed `smfc` package version |
| `start_time` | `float` | Unix timestamp when `Service.run()` started |
| `fan_mode_enforced_count` | `int` | Times fan control was re-acquired after an observed loss (FULL mode drift, or a cleared X14 manual mode flag). A BMC that could not be read is re-acquired too, but not counted. |
| `bmc` | `dict` | BMC identity (manufacturer, product, firmware, platform) |
| `fan_mode` | `dict` | The control verdict and the observed fan mode. `control_held` and `control_detail` come from the last `ControlStatus`; `id`, `name` and `age_s` describe the observed base fan mode; `enforce_fan_mode` and `enforces_full_mode` are static configuration |
| `fan_controllers` | `list` | One entry per controller (see below) |
| `zones` | `dict` | Zone → `{"applied_level_pct": N}` after arbitration |

Per-controller entry fields of note:

- `last_level_pct` — the level this controller **requested** at its last
  evaluation, which is not necessarily the level its zone runs at. On a shared
  zone the arbiter applies `max(level)` across all contributors (§9), so a
  losing controller's `last_level_pct` stays below
  `zones[z]["applied_level_pct"]`. Consumers must keep the two apart: the
  exporter emits them as separate series (`smfc_controller_level_percent` vs.
  `smfc_zone_level_percent`), and smfc-client shows the request in the
  controller row and the applied level in the `IPMI zones (live)` table.
- `temp_min_c` / `temp_max_c` / `level_min_pct` / `level_max_pct` — always
  derived from the **active** steering envelope: the curve's first/last pair
  when `control_function` is set, otherwise the legacy `min_*` / `max_*`
  config keys. This keeps smfc-client's colour-banding consistent with the
  LUT the service actually uses.
- `control_function` — raw breakpoint list (`[[T, L], …]`), empty list in
  legacy mode. smfc-client renders this as the `Curve:` line in verbose mode.
- `devices` — per-device
  `{"name": …, "temp_c": …, "read_errors": …, "read_errors_total": …}` list;
  populated from `controller.device_names()`,
  `controller.last_per_device_temps`, `controller._temp_read_errors` and
  `controller._temp_read_errors_total`. `read_errors` is the *current*
  consecutive failed-read streak of the device (§7.1.4): `0` while it is
  healthy, non-zero when the reported `temp_c` is a reused, stale reading;
  `read_errors_total` is the lifetime count since startup. The exporter renders
  the first as the `smfc_device_temp_read_errors` **gauge** (it is reset by the
  next successful read) and the second as the
  `smfc_device_temp_read_errors_total` **counter** (monotonic, so `rate()` and
  `increase()` work on it).
- `standby_guard` — HD-only; `{"enabled": true, "limit": N, "states": […],
  "array_state": "AAAS", "standby_count": N}`.

### 10.2 HTTP Exporter (`exporter.py`)

`Exporter` owns a `_ExporterServer` (a `ThreadingMixIn + HTTPServer`) and a
daemon thread running `serve_forever()`. Fan control is **never gated on HTTP**:
a bind failure is logged and the service continues without the exporter.

Endpoints:

| Path | Method | Response | Description |
|---|---|---|---|
| `/snapshot` | GET | `application/json` | Full snapshot dict from `build_snapshot()` |
| `/metrics` | GET | `text/plain; version=0.0.4` | Prometheus exposition format from `render_prometheus()` |
| `/healthz` | GET | `text/plain` | `ok\n` — liveness probe, no snapshot required |
| anything else | GET | 404 | |

`render_prometheus(snapshot)` translates the snapshot dict into Prometheus
gauge metrics. Each metric family is preceded by a `# HELP` and `# TYPE`
header. Label values are escaped per the exposition format spec
(`_escape_label_value`). Key metric families:

| Metric | Labels | Description |
|---|---|---|
| `smfc_up` | `version` | Liveness sentinel (value always 1) |
| `smfc_start_time_seconds` | — | Unix start time (dashboards compute uptime) |
| `smfc_bmc_info` | `product_name, firmware_version, manufacturer_name, enforces_full_mode` | BMC identity (value always 1). `enforces_full_mode` is a platform constant, so it rides with the other static facts |
| `smfc_fan_control_held` | — | 1 while `smfc` is in control of the fans, 0 after a loss |
| `smfc_fan_mode_enforced_total` | — | Counter of fan control re-acquisitions after an observed loss |
| `smfc_controller_zone` | `section, type, zone` | Controller-to-zone mapping (value always 1) |
| `smfc_controller_temperature_celsius` | `section, type, zone` | Per-controller aggregated temperature |
| `smfc_device_temperature_celsius` | `section, type, device` | Per-device individual temperature |
| `smfc_device_temp_read_errors` | `section, type, device` | Consecutive failed temperature reads (0=healthy) |
| `smfc_device_temp_read_errors_total` | `section, type, device` | Counter of failed temperature reads since startup |
| `smfc_controller_level_percent` | `section, type, zone` | Fan level requested by controller |
| `smfc_controller_temperature_min_celsius` | `section, type, zone` | Steering window floor |
| `smfc_controller_temperature_max_celsius` | `section, type, zone` | Steering window ceiling |
| `smfc_controller_level_min_percent` | `section, type, zone` | Level window floor |
| `smfc_controller_level_max_percent` | `section, type, zone` | Level window ceiling |
| `smfc_zone_level_percent` | `zone` | Applied level per zone after arbitration |
| `smfc_disk_standby` | `section, device` | Disk standby state (1=standby, 0=active); HD with standby guard only |

The `_ExporterHandler` subclasses `BaseHTTPRequestHandler`. Handler exceptions
are caught, logged at ERROR level, and answered with HTTP 500 so a faulty
handler never crashes the daemon thread.

A sample Grafana dashboard ([`grafana/smfc.json`](https://github.com/petersulyok/smfc/blob/main/grafana/smfc.json)) and a full setup guide covering the exported metrics, a Docker Compose stack, and PromQL examples ([`grafana/GRAFANA.md`](https://github.com/petersulyok/smfc/blob/main/grafana/GRAFANA.md)) are included in the repository.

### 10.3 smfc-client (`client.py`)

`smfc-client` is a read-only console script that prints a one-shot snapshot
of smfc-managed state. It has two operating modes, selected automatically:

```mermaid
flowchart TD
    A[smfc-client starts] --> B[Parse config file]
    B --> C{--standalone?}
    C -- no --> D{exporter.enabled in config?}
    D -- yes --> E[_try_fetch_snapshot\nHTTP GET /snapshot]
    E --> F{success?}
    F -- yes --> G[_format_report_from_snapshot\nonline path]
    F -- no --> H[_format_report\nstandalone path]
    D -- no --> H
    C -- yes --> H
    H --> I[_construct_controllers\ndirect sensor reads]
    I --> J[_format_report\nformat output]
    G --> K[print + exit 0]
    J --> K
```

**Online path** (`_format_report_from_snapshot`): fetches `/snapshot` from the
running smfc service. No subprocesses, no IPMI calls. The data source line in
the report reads `source: smfc service (live snapshot)`. A 1-second timeout
guards the fetch; any failure falls back to the standalone path.

**Standalone path** (`_format_report`): constructs fan controllers directly
(same classes as the service), reads temperatures live, and queries IPMI for
fan levels and fan mode. Slower than the online path and requires access to
`ipmitool` (and optionally `sudo`). The data source line reads
`source: ipmitool (smfc service is not reachable)`. Its controllers are built
per invocation and the control loop never runs, so `last_level` is unpopulated:
every `Level` cell falls back to the zone level read from the BMC
(`_safe_zone_level()`), and the `(zone N applied: …)` annotation of the online
path has no counterpart here.

Both paths produce the same output structure:

1. **Banner** — `smfc-client <version>`, config path, data source line.
2. **BMC block** — product name, fan mode. Verbose adds manufacturer, firmware,
   IPMI version, platform class.
3. **Fan controllers table** — one row per controller: Section, Type, Zones,
   Devices, Temp, Level. On the online path `Level` is the controller's own
   `last_level_pct` (§10.1), *not* the applied zone level: on a shared zone the
   two differ for every controller that lost the arbitration, and showing the
   zone level here would contradict the row's own Temp and window. ANSI
   colour-banding (DIM/GREEN/YELLOW/RED) is applied to Temp and Level cells
   against the controller's own steering window.
4. **Verbose per-controller blocks** (with `--verbose`) — Window line
   (`T=[min..max]C → L=[min..max]%`), optional Curve line for advanced
   control functions, current Temp/Level (again the controller's own request;
   when the zone ended up at a different level it is appended as
   `(zone N applied: Z %)`), optional Standby Guard line (HD),
   indented per-device temperature list. The device table has two conditional
   columns: `State` (HD with standby guard) and `Errors`, the device's lifetime
   failed-read count (§7.1.4), rendered only when at least one device of that
   controller has a non-zero total — on a healthy machine it would be a column
   of zeros in every block. The standalone path always passes `0` there: its
   controllers are built per invocation and carry no history, so the column
   never appears and a failing read surfaces as an `ERROR` temperature cell.
5. **IPMI zones (live)** table — zone-to-applied-level mapping (standalone
   path reads live; online path uses the snapshot's `zones` section).

CLI flags:

| Flag | Short | Default | Effect |
|---|---|---|---|
| `--config FILE` | `-c` | `/etc/smfc/smfc.conf` | Configuration file path |
| `--sudo` | `-s` | off | Prefix `ipmitool`/`smartctl` with `sudo` |
| `--no-color` | `-nc` | off | Disable ANSI colours |
| `--verbose` | `-V` | off | Show per-device temperatures and verbose BMC/controller blocks |
| `--standalone` | `-sa` | off | Force standalone path even when exporter is reachable |

Exit codes mirror the service: `0`=ok, `6`=config error, `8`=IPMI error,
`9`=udev error.

---

## 11. Special features

### 11.1 Standby Guard (`HdFc.run_standby_guard`)

Optional, opt-in feature for RAID arrays of SATA disks. Goal: when *enough*
disks in the array have spun down to STANDBY, force the remaining ones down
too — so the whole array stays parked together, rather than one busy disk
keeping the rest spinning.

Implemented as a `callback_func()` invoked at the start of every `HdFc.run()`
poll. It:

1. issues `smartctl -i -n standby <dev>` per disk to read power state without
   waking the disk,
2. transitions array state ACTIVE → STANDBY (and parks active members with
   `smartctl -s standby,now`) when the count of standby disks crosses
   `standby_hd_limit`,
3. transitions STANDBY → ACTIVE when any disk wakes up.

A `smartctl` error in steps 1–2 (a `sudo` error or a timeout, §6.3.1) is logged,
and the run ends there with the last known array state.

Disabled automatically when `count == 1`.

### 11.2 Piecewise-linear control function (`control_function=`)

`FanController.build_lut(config)` is the single dispatch point that produces
the 101-element `levels_lut` for any controller at startup:

```python
if config.control_function:
    return create_control_function(config.control_function, config.steps)
return create_legacy_lut(config.min_temp, config.max_temp,
                         config.min_level, config.max_level, config.steps)
```

`config.control_function` is populated only when the user provides an explicit
`control_function=` key; otherwise it stays an empty list and `build_lut`
takes the second branch (legacy staircase).

#### Algorithm: `create_control_function(pairs, steps)`

Input: a validated list of `(T, L)` breakpoints (≥ 2, strictly ascending T,
all values in 0–100) and a `steps` count.

**Step 1 — per-degree linear interpolation.**
Walk each segment `(T_i, L_i) → (T_{i+1}, L_{i+1})`, filling `levels[T_i ..
T_{i+1}−1]` with `round(L_i + offset × (L_{i+1} − L_i) / dt)`. Pad the head
(`[0..t_first−1]`) with `l_first` and the tail (`[t_last..100]`) with
`l_last`.

**Step 2 — interior digitalization.**
Divide the interior `[t_first+1 .. t_last−1]` into `steps` equal-width
sub-intervals (the last `interior_len % steps` intervals get one extra degree
to absorb the remainder). Replace each sub-interval with its rounded average,
producing `steps` flat plateaus.

**Step 3 — endpoint pinning.**
Write `levels[t_first] = l_first` and `levels[t_last] = l_last` exactly.
Step 2 does not touch the endpoints (the interior range is exclusive of both);
these writes are a clarity guarantee, not a correction.

Result: `steps + 2` plateaus total — 1 pinned at `t_first`, `steps` in the
interior, 1 pinned at `t_last`. Only the two endpoints are guaranteed exact;
interior plateau values are averages of the underlying linear curve.

#### Validation chain

| Check | Location |
|---|---|
| Syntactic: ≥ 2 pairs, each `T-L`, both integers | `Config.parse_control_function()` |
| Range: T ∈ [0..100], L ∈ [0..100] | `Config.parse_control_function()` |
| Monotonicity: temperatures strictly ascending | `Config.parse_control_function()` |
| Interior range: `(t_last − t_first − 1) ≥ steps` | `Config._read_control_function()` |

When `control_function=` is defined, any `min_temp=` / `max_temp=` / `min_level=`
/ `max_level=` keys in the same section are ignored (and not validated):
`control_function=` takes precedence by design. This state is reported at
`CONFIG` log level as `min_temp/max_temp/min_level/max_level = ignored
(control_function defined)`.

---

## 12. Execution-order summary

```
main()                                          (cmd.py)
└── Service().run()                             (service.py)
    ├── _parse_args()
    ├── atexit.register(exit_func)
    ├── Log(level, output)                      (log.py)
    ├── Config(path)                            (config.py)
    │   ├── _parse_ipmi
    │   ├── _parse_*_sections (×7)
    │   └── _validate_no_duplicate_zones (×7)
    ├── check_dependencies()
    ├── Ipmi(log, config.ipmi, sudo)            (ipmi.py)
    │   ├── _exec_ipmitool(["sdr"]) loop        — wait for BMC
    │   ├── _exec_ipmitool(["bmc","info"])
    │   ├── create_platform(...)                (platform_factory.py)
    ├── platform.start(zones)                   — acquire fan control (FULL mode, or X14 manual mode)
    ├── pyudev.Context()
    ├── for cfg in config.cpu / hd / nvme / gpu / npu / pci / const if cfg.enabled:
    │     instantiate fan controller (calls get_temp once)
    ├── _check_shared_zones()                   — mark deferred_apply
    ├── _start_exporter()                       — Exporter(bind_addr, port, snapshot_fn)
    │     └── Exporter.start()                  — bind socket, spawn daemon thread
    └── loop forever:
        ├── fc.run() for each fc
        │     └── may emit ipmitool raw via Ipmi.set_*_fan_level(s)
        ├── _apply_fan_levels() (if shared_zones)
        ├── _check_fan_mode()                   — platform.check_fan_mode(zones), re-acquire on LOST
        └── time.sleep(wait)
            └── [exporter thread] GET /snapshot → build_snapshot(service)
                                  GET /metrics  → render_prometheus(snapshot)
```

---

## 13. Data flow per cooling iteration (sequence)

```mermaid
sequenceDiagram
    participant S as Service
    participant FC as FanController
    participant I as Ipmi
    participant P as Platform
    participant B as ipmitool/BMC

    Note over S: loop tick
    S->>FC: run()
    FC->>FC: get_temp() — HWMON / smartctl / *-smi
    FC->>FC: smoothing + sensitivity check
    FC->>FC: map T → level

    alt not deferred_apply
        FC->>I: set_multiple_fan_levels(zones, lvl)
        I->>P: set_multiple_fan_levels
        P->>B: raw 0x30 ...
        I->>I: sleep(fan_level_delay)
    end
    FC-->>S: return

    opt shared_zones non-empty
        S->>S: _apply_fan_levels()
        Note right of S: collect (name, zones, level, temp)<br/>compute zone → max(level)
        loop for each changed zone
            S->>I: set_fan_level(zone, level)
            I->>P: set_fan_level
            P->>B: raw 0x30 ...
        end
        S->>S: update applied_levels cache
    end
    S->>S: sleep(wait)
```

---

## 14. Special architectural considerations

Non-obvious behaviors and design choices not covered elsewhere in this
document.

### 14.1 No locking around BMC access

There is only one thread, so this is safe today. If anyone introduces
concurrency in the future, *every* `Ipmi` method assumes it is the sole
caller — the `time.sleep(fan_level_delay)` after each write is the only
synchronization with the BMC and is not thread-safe.

### 14.2 GPU SMI calls are batched across indices

`GpuFc._get_nth_temp(i)` runs `nvidia-smi`/`amd-smi`/`rocm-smi` once per `polling`
interval and caches the *full* per-GPU temperature list. The `i` argument
just indexes into that cache. This is why GPU polling is per-controller,
not per-device — and why the SMI tool is invoked only once even when
monitoring multiple GPUs.

This also shapes error accounting (§7.1.4): a failed or truncated SMI call
raises from the SMI path on the first index and off the empty/partial cache
for every further index, so one bad call costs exactly one tolerance unit per
GPU. The counters of all GPUs in a section therefore advance in lockstep —
`error_tolerance=3` means 3 consecutive *polls*, not 3 SMI calls per GPU.

`NpuFc` follows the same pattern with `npu-smi`, with one difference: `npu-smi`
has no multi-card query, so it is invoked once *per configured card* per polling
interval rather than once per section. The per-poll cache and the lockstep error
accounting above are otherwise identical.

### 14.3 First-poll behavior

`last_time = monotonic() - (polling + 1)` in the base controller
constructor: this forces the first `run()` call to actually poll, regardless
of how soon after startup it happens. Without this, the first iteration
would be a no-op and the fans would sit at the BMC's default level until
the first elapsed polling interval.

The constructor's `get_temp()` call is deliberately outside the
`error_tolerance` budget (§7.1.4): the per-device cache is still empty at that
point, so there is no last known good value to reuse and a device that cannot
be read at startup still aborts the service.

### 14.4 `last_level == 0` is treated as "not initialized"

`Service._collect_desired_levels` filters out controllers with
`last_level <= 0`, meaning a brand-new controller that hasn't completed a
full poll cycle does not participate in arbitration. This avoids a race
where a deferred controller wins a zone with a stale `0%` desired level on
the first iteration.

---

## 15. Release and distribution

`smfc` ships across three coordinated GitHub repositories. Source lives in the main repo; signed APT and DNF repositories are hosted as separate repos so that build state, GPG signing material, and accumulated package metadata stay out of the source tree.

### 15.1 Three-repository architecture

| Repository | Role | Branch layout |
|---|---|---|
| [`petersulyok/smfc`](https://github.com/petersulyok/smfc) | Source, tests, build workflows | `main` |
| [`petersulyok/smfc-deb`](https://github.com/petersulyok/smfc-deb) | Signed APT repository (Debian/Ubuntu family) | `main` (workflow + config), `gh-pages` (served reprepro output) |
| [`petersulyok/smfc-rpm`](https://github.com/petersulyok/smfc-rpm) | Signed DNF repository (Fedora/RHEL family) | `main` (workflow + config), `gh-pages` (served createrepo_c output) |

Both `smfc-deb` and `smfc-rpm` use the `gh-pages` branch as the GitHub Pages source, exposing the repository at `https://petersulyok.github.io/smfc-deb/` and `https://petersulyok.github.io/smfc-rpm/` respectively.

Every long-lived branch is guarded by a repository ruleset that blocks deletion and force pushes: `main` in `smfc` ("Protect main"), and both `main` and `gh-pages` in `smfc-deb` and `smfc-rpm` ("Protect main and gh-pages"). No status checks or pull requests are required, so direct pushes to `main` and the publish workflows' fast-forward pushes to `gh-pages` are unaffected. The rulesets have no bypass actors: rewriting or recreating a protected branch (e.g. resetting `gh-pages`) requires setting the ruleset to *Disabled* first, under Settings → Rules → Rulesets.

### 15.2 Release trigger flow

```mermaid
flowchart LR
    REL([release: published<br/>vX.Y.Z]) --> PKG[packages.yml]
    subgraph smfc[petersulyok/smfc]
        PKG --> BD[build-deb]
        PKG --> BR[build-rpm<br/>fc44 / fc45 / el10]
        BR --> TR[test-rpm<br/>fc44 / fc45 / el10]
        BD --> PUB[publish job]
        TR --> PUB
        PUB -- attach assets --> REL
    end
    PUB -- repository_dispatch<br/>package-published --> DEB[smfc-deb<br/>publish-deb.yml]
    PUB -- repository_dispatch<br/>package-published --> RPM[smfc-rpm<br/>publish-rpm.yml]
    DEB -- push --> GHP1[(gh-pages<br/>reprepro)]
    RPM -- push --> GHP2[(gh-pages<br/>createrepo_c)]
    GHP1 --> AU([apt users])
    GHP2 --> DU([dnf users])
```

Sequence on release:

1. `release: published` event fires `packages.yml` in `smfc` (it can also be run manually — see §15.5).
2. `build-deb` and `build-rpm` jobs run in parallel. `build-deb` produces `smfc_X.Y.Z_all.deb`. `build-rpm` is a matrix job that builds one SRPM with `rpmbuild -bs` and rebuilds it with `mock` for each target (`fedora-44-x86_64`, `fedora-45-x86_64`, `alma+epel-10-x86_64`), producing `smfc-X.Y.Z-1.fc44.noarch.rpm`, `smfc-X.Y.Z-1.fc45.noarch.rpm` and `smfc-X.Y.Z-1.el10.noarch.rpm`. Each RPM carries the `python(abi)` and `python3.Xdist(pyudev)` dependencies of its own target.
3. The `test-rpm` matrix job installs each RPM in a container of its target (`fedora:44`, `fedora:45`, `almalinux:10`) from the default repositories of the image, without EPEL, and runs `smfc -v`, so a dependency error stops the pipeline before anything is published.
4. The `publish` job (after the DEB build and all RPM tests succeed) downloads all artifacts, attaches them as **release assets** (public, version-pinned downloads), and fires a `repository_dispatch` event of type `package-published` with `client_payload.release_tag` set, to both downstream repos.
5. Each downstream workflow downloads its packages from the release page, refreshes the repository metadata, and pushes to `gh-pages`. `publish-rpm.yml` puts each RPM in the tree of its dist tag (see §15.3). GitHub Pages auto-deploys.

Cross-repo dispatch requires the `PACKAGE_REPO_DISPATCH_TOKEN` secret in `smfc` — a fine-grained PAT with `Contents: Read and write` on both `smfc-deb` and `smfc-rpm`. The default `GITHUB_TOKEN` cannot dispatch across repositories.

### 15.3 Package repository workflows

| Aspect | `smfc-deb/publish-deb.yml` | `smfc-rpm/publish-rpm.yml` |
|---|---|---|
| Tool | `reprepro` | `createrepo_c` + `rpm-sign` |
| Runner | `ubuntu-latest` | `ubuntu-latest` in `fedora:latest` container |
| Output structure | `dists/stable/…`, `pool/main/s/smfc/*.deb` | one tree for each target: `fedora/<NN>/` and `el10/`, each with its `*.rpm` and `repodata/` |
| Version retention | **Latest only** (reprepro replaces previous versions in a suite) | **All versions retained** in each tree (createrepo_c accumulates) |
| Signing | `Release` + `InRelease` metadata signed with `SignWith: <KEYID>` | each new `.rpm` signed with `rpm --addsign`; one `repomd.xml.asc` detached signature for each tree |
| Manual trigger | `workflow_dispatch` with `release_tag` input | same |
| Idempotency | re-export metadata if the same version is already present | `createrepo_c --update` is naturally idempotent |

The RPM trees on `gh-pages` follow the dist tag of each package:

| Dist tag | Tree | `.repo` file | `baseurl` |
|---|---|---|---|
| `fcNN` | `fedora/NN/` | `smfc.repo` | `…/smfc-rpm/fedora/$releasever/` |
| `elNN` | `elNN/` | `smfc-el.repo` | `…/smfc-rpm/el$releasever_major/` |

An RPM with any other dist tag stops the workflow before the push. `dnf` fills in `$releasever` and `$releasever_major` on the host, so each host reads the tree of its own release. A noarch Python RPM is not portable across releases: the build adds `python(abi) = 3.x` and `python3.xdist(...)` dependencies for the Python of the build target. So each target has its own RPM and its own tree. A new Fedora release needs a new `mock` target in `packages.yml` before users upgrade to it; otherwise `dnf` stops with a metadata error for the missing tree.

The root of `gh-pages` also has an older Fedora tree (`packages/*.rpm` and `repodata/`), for `smfc.repo` files with the root as `baseurl`. During a transition period, two steps of `publish-rpm.yml` keep it alive: the newest Fedora RPM is also copied to `packages/`, and a new `fedora/NN/` tree gets the earlier `.fcNN` RPMs of the root. `createrepo_c` reads only `packages/*.rpm` for the root (`--pkglist`), so the root metadata never lists the RPMs of the other trees. At the end of the transition, both steps are removed, and `packages/` and the root `repodata/` are deleted.

For users who need a specific historical version, the corresponding `.deb` / `.rpm` remains downloadable from the GitHub release page even after the APT repo has moved on to a newer release.

### 15.4 Signing and trust model

A single dedicated GPG key (RSA 4096, 5-year expiry) signs both repositories. The key is **independent of the project maintainer's personal key**, generated specifically for package signing.

| Material | Stored where | Visibility |
|---|---|---|
| Private key (`smfc-repo-private.asc`) | `REPO_SIGNING_GPG_KEY` secret on `smfc-deb` **and** `smfc-rpm` | Workflow-only |
| Public key (`smfc-repo.gpg`) | Committed on `main` and served from `gh-pages` in both repos | Public (users import to verify) |
| Key ID | Embedded in `conf/distributions` (DEB) and `_gpg_name` macro (RPM) | Public |

The signing key never lives in the `smfc` source repository or in `smfc/packages.yml`. A compromise of `smfc` source alone cannot produce signed packages — the trust boundary is the downstream publishing repositories.

### 15.5 Operating and testing the pipeline

`packages.yml` also accepts a manual **`workflow_dispatch`** trigger with a `release_tag` input, so the full build → attach → dispatch → downstream-publish chain can be run against any existing release without cutting a new version. Both downstream publishes are idempotent (reprepro re-exports if the version is already present; `createrepo_c --update` is idempotent) and the asset attach uses `--clobber`, so re-running against an already-published tag is safe. Use this to validate the pipeline — including the cross-repo `PACKAGE_REPO_DISPATCH_TOKEN` — after any workflow change.

A **`pull_request`** trigger runs `build-deb`, `build-rpm` and `test-rpm` on every pull request that changes `smfc.spec`, `debian/`, `pyproject.toml` or `packages.yml`. The `publish` job is skipped for pull requests (`if: github.event_name != 'pull_request'`), so a packaging change is built and install-tested on every target before the merge without touching a release or the downstream repositories.

Non-obvious constraints:

- **`mock` needs a `--privileged` container.** Without it, `mock` cannot mount `/proc` in its chroot. `--isolation=simple` selects the plain chroot (no `systemd-nspawn` inside a container), and `--no-bootstrap-image` avoids pulling a bootstrap image with `podman`, which the container does not have.
- **Each `mock` target installs only the `BuildRequires` of `smfc.spec`.** A build dependency that the host or a Fedora meta-package happens to pull in, but the spec does not name, breaks the EL10 build — e.g. `pyproject-rpm-macros`, which `python3-devel` requires on Fedora but not on EL10.

- **Re-running a failed *release* run reuses the workflow file pinned to the release tag's commit, not `main`.** A fix committed to `main` does not apply to a re-run of the original release run; re-trigger via `workflow_dispatch` (which uses `main`) or cut a new release.
- **PyPI publishing (`publish.yml`) also fires on `release: published` and rejects re-uploading an existing version**, so deleting and recreating a release to retry package publishing fails at the PyPI step. The `workflow_dispatch` path does not touch PyPI.
- **The `publish` job runs on a bare runner with no `actions/checkout`**, so `gh release upload` needs an explicit `-R ${{ github.repository }}` (otherwise `gh` fails to detect the repo with `fatal: not a git repository`), and the job declares `permissions: contents: write` for the upload.

---

## 16. Where to look next

- `test/test_*.py` — unit tests structured per source file; the
  `MockDevices` / `factory_mockdevice` helpers in `test/test_mocks.py`
  illustrate how the udev path is exercised without real hardware.
- `config/samples/*.conf` — eleven canonical configurations covering the
  common deployment shapes (CPU-only, HD-only, mixed, multi-curve, GPU,
  NPU, PCI, CONST-only, X9, X10QBi, advanced control function).
- `README.md` chapters 6 (IPMI thresholds), 10 (configuration), 11 (run).
- `DEVELOPMENT.md` for the contributor workflow.
