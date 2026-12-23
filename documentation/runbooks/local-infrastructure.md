# Runbook: local infrastructure (Docker Compose)

Run from the repository root. In **Git Bash**, prefix commands that pass container paths with
`MSYS_NO_PATHCONV=1`, otherwise `/opt/...` is rewritten to `C:/Program Files/Git/opt/...`.
PowerShell is not affected.

## First start
```powershell
copy infra\compose\.env.example infra\compose\.env   # then put strong random values in it
docker compose -f infra/compose/compose.yaml up -d --build
docker compose -f infra/compose/compose.yaml ps        # all healthy, bootstrap "Exited (0)"
```

## Health check (run after any version/config change)
```powershell
docker compose -f infra/compose/compose.yaml run --rm spark-client /opt/lakehouse/smoke/iceberg_smoke.py
```
Expect `SMOKE TEST PASSED`, exit code 0.

## Web UIs (bound to localhost only)
| UI | URL |
|---|---|
| Spark master | http://localhost:8080 |
| Spark workers | http://localhost:8081, http://localhost:8082 |
| Spark driver (while a job runs) | http://localhost:4040 |
| Lakekeeper (catalog UI + Swagger at `/swagger-ui/`) | http://localhost:8181 |
| RustFS console (login = `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY`) | http://localhost:9001 |

## Stop / reset
| Goal | Command |
|---|---|
| Stop, keep data | `docker compose -f infra/compose/compose.yaml down` |
| **Delete all lakehouse data** (bucket + catalog) | `docker compose -f infra/compose/compose.yaml down -v` |

`down -v` deletes the `rustfs-data` and `catalog-db-data` volumes. Never run it against an
environment whose data you need.

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `spark-master` unhealthy | RPC binds to the container IP; healthcheck must probe `spark-master:7077`, not `localhost` |
| Workers registered but job hangs "Initial job has not accepted any resources" | executor request > worker offer; check `spark.executor.memory`/`cores` vs worker `--memory`/`--cores` |
| `Table does not exist … at location …metadata.json` on `DROP … PURGE` | `rest-catalog-purge=true` missing from spark-defaults.conf |
| `CatalogNotFoundException: catalog 'x'` in logs | use fully qualified `lakehouse.ns.table` names |
| Container exit code 137 | OOM-killed: raise the container limit or lower heap/overhead |
| `bootstrap` exits 1 | read its log: each step prints the HTTP status and body |

## Container internals lab
```bash
# namespace IDs of two containers vs the Docker VM
M=$(docker inspect -f '{{.State.Pid}}' lakehouseops-spark-master-1)
docker run --rm --privileged --pid=host alpine:3.20 ls -l /proc/1/ns /proc/$M/ns

# cgroup limits as the container sees them
docker compose -f infra/compose/compose.yaml exec spark-worker-1 \
  bash -c 'cat /sys/fs/cgroup/{memory.max,cpu.max,pids.max}'

# OOM kill demo
docker run --rm --memory 128m --memory-swap 128m --entrypoint python3.12 \
  lakehouseops/spark:4.1.3-iceberg1.12.0-py3.12 -c "x=[bytearray(50<<20) for _ in range(10)]"; echo $?
```
Results and explanations: [container-internals.md](../learning/container-internals.md).

## Giving Docker more memory (recommended before Phase 7)
Docker Desktop's WSL2 VM currently has ~8 GB of the machine's 16 GB. Create
`%UserProfile%\.wslconfig`:
```ini
[wsl2]
memory=11GB
processors=10
```
then `wsl --shutdown` (stops Docker Desktop and all WSL distros) and restart Docker Desktop.
