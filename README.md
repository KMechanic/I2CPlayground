# Day 19 — I2C Playground 🔌

> Simulate the I2C bus protocol entirely in Python — encode, decode, NACK, clock stretch, animate.

## What This Project Does

This project simulates the **I2C (Inter-Integrated Circuit)** protocol — the 2-wire language that microcontrollers use to talk to sensors like the **MPU6050 accelerometer** (the one you'll connect for real in v2.0).

Three simulation scenarios run in order, then you choose one to animate live:

| Scenario | Description |
|----------|-------------|
| **1 — Normal write** | All bytes ACK'd. Happy path. Use this for your screen recording. |
| **2 — NACK simulation** | Slave refuses byte 1. Shows error / abort sequence. |
| **3 — Clock stretching** | Slave holds SCL LOW after byte 0, making the master wait. |

---

## I2C Protocol — Quick Reference

```
          START       ADDR+W   ACK   DATA[0]  ACK   DATA[1]  ACK   STOP
SDA:  ─╮ ─[11010000]─[0]─ ─[00000100]─[0]─ ─[11111111]─[0]─ ╭─
      │                                                        │
SCL:  ─╯ ‾|_|‾|_|‾|_|‾|_|‾|_|‾|_|‾|_|‾|_|‾|_|‾|_|‾|_|‾|_| ╰─
```

Key rules:
- **SDA only changes when SCL is LOW** (except START/STOP)
- **START**: SDA HIGH→LOW while SCL HIGH
- **STOP**: SDA LOW→HIGH while SCL HIGH
- **ACK** = slave pulls SDA LOW (bit=0) after each byte
- **NACK** = SDA stays HIGH (bit=1) → error or transfer end
- **I2C is MSB first** — bit 7 goes out before bit 0
- **Clock stretching** — slave holds SCL LOW before ACK to pause master

---

## Setup & Run (macOS M4)

### First time only:
```bash
bash setup.sh
```
This creates a virtual environment, installs numpy, matplotlib, and mediapipe.

### Every time after:
```bash
bash run.sh
```
Or manually:
```bash
source venv_day19/bin/activate
python main.py
```

### To deactivate the venv when done:
```bash
deactivate
```

---

## File Structure

```
Day19/
├── Day19_i2c_playground.py   ← main project (all logic + animation)
├── setup.sh                  ← one-time setup script
├── run.sh                    ← launch script (auto-created by setup.sh)
└── README.md                 ← this file
```

---

## Tech Stack

| Library | Why |
|---------|-----|
| `struct` | Pack Python integers into raw bytes (big-endian 16-bit — exactly how MPU6050 sends data) |
| `numpy` | Array slicing for signal timelines |
| `matplotlib.animation.FuncAnimation` | Frame-by-frame waveform animation |
| `matplotlib.pyplot.step()` | Step/staircase plot — perfect for digital signals |

---

## Code Architecture

```
main()
  │
  ├─ pack_sensor_data()        → list of 8 bytes (struct.pack)
  │
  ├─ I2CEncoder.encode()
  │     ├─ _i2c_start()        → appends START condition samples
  │     ├─ _i2c_send_byte()    → 8 bits MSB-first + ACK/NACK bit
  │     │     └─ _i2c_bit()    → 1 bit = SCL LOW phase + SCL HIGH phase
  │     └─ _i2c_stop()         → appends STOP condition samples
  │
  ├─ I2CDecoder.decode()
  │     ├─ Find START (SDA falls while SCL HIGH)
  │     ├─ Sample SDA at each SCL rising edge
  │     └─ Group into bytes: [8 bits] + [ACK bit]
  │
  ├─ unpack_sensor_data()      → recover original numbers (struct.unpack)
  │
  └─ animate_i2c()
        └─ FuncAnimation → update() reveals more samples each frame
```

---

## NACK Simulation

NACK is simulated by setting the ACK bit HIGH (1) instead of LOW (0).

```python
# In encoder — NACK the 2nd data byte:
encoder.encode(address=0x68, data_bytes=data, nack_at_byte=1)
```

When the decoder sees the NACK bit, it sets `had_nack=True` and stops decoding.

**Real-world causes of NACK:**
- Device not present at that address
- Slave buffer full / not ready
- Invalid command byte
- Last byte of a read (master sends NACK to signal "done reading")

---

## Clock Stretching

Clock stretching inserts extra SCL-LOW samples before the ACK clock pulse.

```python
# In encoder — slave stretches after byte 0:
encoder.encode(address=0x68, data_bytes=data, stretch_at_byte=0)
```

The blue shaded region in the animation marks the stretched period.

**Real-world causes of clock stretching:**
- Slow EEPROM write cycle completing
- Sensor doing an ADC conversion
- Slave CPU interrupt handler running
- I2C multiplexer switching channels

---

## v2.0 Bridge (Real Hardware)

In v2.0 you'll connect an MPU6050 to a Raspberry Pi Pico like this:

```
MPU6050        Pico
  VCC  ────────  3.3V
  GND  ────────  GND
  SDA  ────────  GP4  (or any SDA-capable pin)
  SCL  ────────  GP5  (or any SCL-capable pin)
  AD0  ────────  GND  (sets address to 0x68)
```

MicroPython code:
```python
from machine import I2C, Pin
i2c = I2C(0, sda=Pin(4), scl=Pin(5), freq=400_000)
# Read 14 bytes starting at register 0x3B (accel + temp data)
data = i2c.readfrom_mem(0x68, 0x3B, 14)
```

Today you understand exactly what those 14 bytes mean and how they travel over SDA/SCL. 🎉

---

## Common Fixes

| Problem | Fix |
|---------|-----|
| **Bit order wrong** | I2C is MSB first — bit 7 before bit 0. Check `range(7, -1, -1)` in `_i2c_send_byte()`. |
| **ACK bit missing** | It's the 9th bit after every byte. LOW=ACK, HIGH=NACK. |
| **Decoder finds no bits** | Check START detection — SDA must fall while SCL is HIGH. |
| **Animation too slow** | Reduce `SAMPLES_PER_HALF_BIT` at top of file (e.g., 4 instead of 8). |
| **Animation too fast** | Increase `interval=` in `FuncAnimation(... interval=50 ...)`. |
| **mediapipe install fails** | Apple Silicon: `pip install mediapipe` (no version pin) usually works. |

---

## Shipped ✓

- [x] Encoder produces valid I2C byte packets with START/STOP/ACK bits
- [x] Decoder recovers the original data (round-trip verified)
- [x] SDA and SCL timing shown in animated plot
- [x] NACK simulation implemented
- [x] Clock stretching implemented
- [x] README filled in