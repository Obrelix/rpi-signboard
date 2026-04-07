#!/bin/bash
set -e
echo "=== RPi Signboard Install ==="

# System dependencies
echo "Installing system packages..."
sudo apt-get update -qq
sudo apt-get install -y -qq python3-pip

# Python dependencies
echo "Installing Python packages..."
sudo pip3 install --break-system-packages \
    numpy Pillow pygame "python-socketio[client]"

# rgbmatrix (shared with rpi-radio; install from source if present)
if [ -d /home/obrelix/rpi-rgb-led-matrix/bindings/python ]; then
    echo "Installing rgbmatrix..."
    cd /home/obrelix/rpi-rgb-led-matrix/bindings/python
    sudo pip3 install --break-system-packages .
else
    echo "WARNING: rpi-rgb-led-matrix not found at /home/obrelix/rpi-rgb-led-matrix"
    echo "Install from: https://github.com/hzeller/rpi-rgb-led-matrix"
fi

# Systemd service
echo "Installing systemd service..."
cd /home/obrelix/rpi-signboard
sudo cp rpi-signboard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable rpi-signboard

echo ""
echo "=== Install complete ==="
echo "Start with: sudo systemctl start rpi-signboard"
echo "Logs:       sudo journalctl -u rpi-signboard -f"
