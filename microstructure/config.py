"""Default request settings. Everything here can be overridden from the CLI."""

DATASET = "GLBX.MDP3"   # CME Globex, MDP 3.0 feed
SYMBOL = "ES.c.0"       # front-month E-mini S&P 500, calendar-rolled continuous
STYPE_IN = "continuous"

# 15 minutes around the US cash open (09:30 ET = 14:30 UTC in winter)
DATE = "2026-11-18"
START = "14:30"
END = "14:45"

# Refuse any single request above this many USD unless --max-cost is raised
MAX_COST_USD = 5.0

# Forward horizons used to test whether book imbalance predicts the next move
HORIZONS = ["100ms", "1s", "10s"]

# Book depth used for the multi-level imbalance
DEPTH_LEVELS = 5

DATA_DIR = "data"
OUT_DIR = "results"
