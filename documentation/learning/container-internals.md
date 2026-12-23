# Lab: container internals on our own stack

All results below were produced on 2026-12-23 against the running LakehouseOps Compose stack
(Docker Desktop, WSL2 kernel 6.18, cgroup v2). Commands are in
[the runbook](../runbooks/local-infrastructure.md#container-internals-lab).

> A container is an ordinary Linux process that the kernel gives
> **(1) its own view of the system** (namespaces) and **(2) a resource budget** (cgroups).
> There is no "container" object in the kernel.

## 1. Namespaces: what a process can see

Namespace IDs (inode numbers of `/proc/<pid>/ns/*`), seen from the Docker VM:

| Namespace | Docker VM | spark-master | spark-worker-1 | Meaning |
|---|---|---|---|---|
| pid | 4026532283 | 4026532636 | 4026532713 | own process tree |
| net | 4026532223 | 4026532638 | 4026532715 | own interfaces, IP, ports, `localhost` |
| mnt | 4026532282 | 4026532397 | 4026532710 | own filesystem tree |
| uts | 4026532212 | 4026532398 | 4026532711 | own hostname |
| ipc | 4026532199 | 4026532635 | 4026532712 | own shared memory / semaphores |
| cgroup | 4026532210 | 4026532637 | 4026532714 | own view of the cgroup tree |
| **user** | **4026531837** | **4026531837** | **4026531837** | **shared: NOT isolated** |

### PID namespace
Inside `spark-master`, the Spark Java process is **PID 1** and only 6 processes are visible.
The Docker VM sees the same process as **PID 43404**. PID 1 matters: it receives
`docker stop`'s SIGTERM and must reap zombie processes.

### User namespace (the important security finding)
Docker does not create a user namespace by default. UID 185 (`spark`) inside the container
**is** UID 185 on the host; root in a container is root on the host if it escapes.
Mitigations used in this project:
- images run as non-root (Spark: 185, RustFS: 10001);
- `no-new-privileges` on RustFS (blocks setuid escalation);
- read-only bind mounts for configuration.

Stronger options (later): rootless Docker or `userns-remap`, and on Kubernetes
`runAsNonRoot`, `allowPrivilegeEscalation: false`, dropped capabilities.

### Network namespace
Each container has its own `eth0` + `lo` and an IP on the `lakehouse` bridge
(master 172.19.0.5, worker 172.19.0.6). Names resolve via Docker's embedded DNS
`127.0.0.11`.

**Bug we hit because of this:** the Spark master binds RPC port 7077 to its `--host`
address (the container IP), not to `localhost`. A healthcheck probing `localhost:7077` was
refused although the master was fine. Lesson: `localhost` means *this network namespace
only*, and services bind to specific addresses.

### Mount namespace
- `/` is an **overlay** filesystem: read-only image layers + a thin writable layer that
  disappears with the container.
- `spark-defaults.conf` is a **read-only bind mount**; `touch` fails with
  `Read-only file system`.
- Its filesystem type is **9p**: that is how the WSL2 VM reaches the Windows `D:` drive.
  9p is slow. Fine for config files, bad for data. Data lives in named volumes.

## 2. cgroups v2: what a process can use

Inside `spark-worker-1` (Compose limits: 2 CPUs, 2048 MiB, no swap, 1024 PIDs):

| File | Value | Meaning |
|---|---|---|
| `memory.max` | 2147483648 | 2048 MiB hard limit |
| `memory.swap.max` | 0 | no swap (`memswap_limit` = `mem_limit`) |
| `memory.current` | 238 MiB | worker daemon idle |
| `cpu.max` | `200000 100000` | 200 ms of CPU per 100 ms period = 2 CPUs |
| `pids.max` | 1024 | fork-bomb protection |

### Who respects the limits?

| Runtime | CPUs reported | Reads cgroups? |
|---|---|---|
| `nproc` | 16 | no (only CPU affinity) |
| Python `os.cpu_count()` | 16 | **no** |
| JVM 17 | **2** (`Provider: cgroupv2`) | yes; default max heap = 512 MiB = 25 % of 2 GiB |

**Consequence:** Python code that sizes thread/process pools with `os.cpu_count()` starts 16
workers on a 2-CPU budget and gets throttled. Our Python services must configure
concurrency explicitly. Spark is safe because cores are passed explicitly
(`--cores 2`, `spark.executor.cores 2`).

### Enforcement: memory kills, CPU throttles

**Memory:** a Python process allocating 50 MiB chunks in a 128 MiB container:
```
allocated 50 MiB
allocated 100 MiB
exit code: 137          # 128 + 9 = killed by SIGKILL
OOMKilled=true
```
No `MemoryError`, no cleanup, no log line: the kernel OOM killer ends the process.
In Spark this shows up as "executor lost"; the container budget must cover JVM heap +
`spark.executor.memoryOverhead` + Python worker processes.

**CPU:** 4 busy processes for 5 s in a container limited to 0.5 CPU:
```
usage_usec     2884968   # 2.9 s of CPU instead of ~20 s
nr_periods     57
nr_throttled   57        # throttled in every 100 ms period
throttled_usec 18022864  # 18 s spent waiting for quota
```
Nothing fails; everything is slower. CPU limits hurt latency, memory limits kill.

## 3. How this shaped our Compose budget
- Worker container 2048 MiB ≥ daemon (384 MiB) + executor heap (1 GiB) + overhead (384 MiB)
  + headroom for Python workers.
- No swap anywhere: an over-budget container fails visibly instead of thrashing.
- `pids` limits on every service.
- Ports published on `127.0.0.1` only.
