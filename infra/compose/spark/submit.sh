#!/usr/bin/env bash
# spark-submit wrapper for the Compose environment (client deploy mode).
#
# In client mode the driver runs in THIS container and executors connect back to it,
# so the driver must advertise an address executors can reach: the container's IP on
# the compose network. (Spark standalone has no cluster mode for Python apps - ADR-0006.)
set -euo pipefail
exec /opt/spark/bin/spark-submit \
  --deploy-mode client \
  --conf "spark.driver.host=$(hostname -i | awk '{print $1}')" \
  "$@"
