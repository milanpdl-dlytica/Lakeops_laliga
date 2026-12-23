"""spark-submit needs a Python *file*; this launcher delegates to the installed package.

spark-submit /opt/lakehouse/jobs/spark_entrypoint.py check
"""

from lakehouseops.jobs.cli import main

if __name__ == "__main__":
    main()
