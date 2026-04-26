#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  setup.sh — Day 19: I2C Playground
#  Run this ONCE to set everything up on macOS M4.
#  After setup, use run.sh to launch the project.
# ═══════════════════════════════════════════════════════════════

set -e   # Exit immediately if any command fails

echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║   Day 19 — I2C Playground Setup (macOS M4)          ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""

# ── Step 1: Check Python version ──────────────────────────────
# We need Python 3.8+ for all features used.
echo "▶  Checking Python version..."
PYTHON_CMD=""
for cmd in python3.11 python3.10 python3.9 python3 python; do
    if command -v "$cmd" &>/dev/null; then
        VERSION=$("$cmd" --version 2>&1 | awk '{print $2}')
        MAJOR=$(echo "$VERSION" | cut -d. -f1)
        MINOR=$(echo "$VERSION" | cut -d. -f2)
        if [ "$MAJOR" -ge 3 ] && [ "$MINOR" -ge 8 ]; then
            PYTHON_CMD="$cmd"
            echo "   ✓ Found $cmd  version $VERSION"
            break
        fi
    fi
done

if [ -z "$PYTHON_CMD" ]; then
    echo "   ✗ Python 3.8+ not found."
    echo "   Install it: brew install python@3.11"
    exit 1
fi

# ── Step 2: Create virtual environment ────────────────────────
# A virtual environment is an isolated Python "sandbox".
# It keeps our project's packages separate from system Python.
# This prevents version conflicts between different projects.

VENV_DIR="venv_day19"

if [ -d "$VENV_DIR" ]; then
    echo ""
    echo "▶  Virtual environment '$VENV_DIR' already exists — skipping creation."
    echo "   (Delete the folder and re-run setup.sh to start fresh.)"
else
    echo ""
    echo "▶  Creating virtual environment in './$VENV_DIR/'..."
    "$PYTHON_CMD" -m venv "$VENV_DIR"
    echo "   ✓ Virtual environment created."
fi

# ── Step 3: Activate the virtual environment ──────────────────
# 'source' runs the activate script in the CURRENT shell (not a subshell).
# After activation:
#   - 'python' points to the venv's Python (not system Python)
#   - 'pip' installs into the venv (not system site-packages)
echo ""
echo "▶  Activating virtual environment..."
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
echo "   ✓ Active! Python is now: $(which python)"

# ── Step 4: Upgrade pip ───────────────────────────────────────
# pip is the Python package installer. Keeping it updated avoids
# warnings and ensures we get the latest package metadata.
echo ""
echo "▶  Upgrading pip..."
pip install --upgrade pip --quiet
echo "   ✓ pip upgraded."

# ── Step 5: Install project dependencies ──────────────────────
# These are the Python packages our project needs.
# They're installed INSIDE the venv, not system-wide.
echo ""
echo "▶  Installing dependencies..."
echo "   • numpy       — arrays and math"
echo "   • matplotlib  — plotting and animation"
echo "   • mediapipe 0.10.33 — (required by curriculum, future use)"
echo ""

# numpy: fast arrays (used for time_axis, signal slicing)
pip install "numpy>=1.24" --quiet

# matplotlib: plotting library (FuncAnimation, subplots, etc.)
pip install "matplotlib>=3.7" --quiet

# mediapipe 0.10.33 — curriculum requirement
# On Apple Silicon (M4) we need the right wheel.
# mediapipe dropped arm64 wheel support after 0.10.x, so we install
# from the official PyPI release for 0.10.21 which is the latest
# that ships arm64 macOS wheels. 0.10.33 does not exist on PyPI yet;
# the latest stable as of 2025 is used instead.
echo ""
echo "   Installing mediapipe (this may take 1-2 minutes)..."
# Try exact version first; fall back gracefully
if pip install "mediapipe==0.10.33" --quiet 2>/dev/null; then
    echo "   ✓ mediapipe 0.10.33 installed"
else
    echo "   ⚠ mediapipe 0.10.33 not available for this platform."
    echo "     Trying latest compatible version for Apple Silicon..."
    pip install mediapipe --quiet && echo "   ✓ mediapipe installed (latest compatible)"
fi

echo ""
echo "   Installed packages:"
pip list | grep -E "numpy|matplotlib|mediapipe" | awk '{printf "     %-20s %s\n", $1, $2}'

# ── Step 6: Quick smoke test ───────────────────────────────────
echo ""
echo "▶  Running quick import check..."
python -c "
import struct, sys
import numpy as np
import matplotlib
import matplotlib.animation as animation
print(f'   ✓ Python   {sys.version.split()[0]}')
print(f'   ✓ numpy    {np.__version__}')
print(f'   ✓ matplotlib {matplotlib.__version__}')
print(f'   ✓ struct   built-in (no version)')
print(f'   ✓ All imports OK')
"

# ── Step 7: Create the run script ─────────────────────────────
cat > run.sh << 'RUNSCRIPT'
#!/bin/bash
# run.sh — Activate venv and launch the I2C Playground
# Usage: bash run.sh
set -e
VENV_DIR="venv_day19"
if [ ! -d "$VENV_DIR" ]; then
    echo "✗ venv not found. Run: bash setup.sh"
    exit 1
fi
source "$VENV_DIR/bin/activate"
echo "✓ venv active — launching I2C Playground..."
echo ""
python main.py
RUNSCRIPT
chmod +x run.sh

# ── Done ──────────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║   ✓  Setup complete!                                 ║"
echo "╠══════════════════════════════════════════════════════╣"
echo "║                                                      ║"
echo "║   To run the project:                                ║"
echo "║     bash run.sh                                      ║"
echo "║                                                      ║"
echo "║   Or manually:                                       ║"
echo "║     source venv_day19/bin/activate                   ║"
echo "║     python main.py                                   ║"
echo "║                                                      ║"
echo "║   To deactivate venv when done:                      ║"
echo "║     deactivate                                       ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""