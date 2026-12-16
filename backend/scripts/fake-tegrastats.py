"""Emit synthetic tegrastats lines so the dashboard GPU card can be exercised off-board.

Used only in local development:

    THOR_TEGRASTATS="python scripts/fake-tegrastats.py" python scripts/dev.py

It accepts and ignores the real `--interval` flag.
"""

import math
import sys
import time

interval = 1.0
for index, arg in enumerate(sys.argv):
    if arg == "--interval" and index + 1 < len(sys.argv):
        interval = max(0.2, int(sys.argv[index + 1]) / 1000.0)

started = time.time()
while True:
    phase = (time.time() - started) % 12.0
    util = int(max(0, 55 + 45 * math.sin(phase)))
    temp = 46.0 + 6.0 * math.sin(phase / 3.0)
    gpu_mw = int(9000 + 12000 * (util / 100.0))
    print(
        f"RAM 39847/60087MB (lfb 10x4MB) CPU [0%@2600,1%@2600] "
        f"GR3D_FREQ {util}% cpu@42.75C tj@43.031C gpu@{temp:.3f}C soc345@43.031C "
        f"VDD_GPU {gpu_mw}mW VDD_CPU 5000mW",
        flush=True,
    )
    time.sleep(interval)
