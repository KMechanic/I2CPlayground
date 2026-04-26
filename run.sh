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
