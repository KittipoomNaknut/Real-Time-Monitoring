import os

# canvas sizes in tests are logical px: don't pick up the developer's HiDPI scale
os.environ["LIVEPLOT_SCALE"] = "1"
