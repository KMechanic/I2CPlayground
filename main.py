#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════╗
║         DAY 19 — I2C Playground (Advanced)                       ║
║         Simulate the I2C protocol entirely in Python             ║
╚══════════════════════════════════════════════════════════════════╝

WHAT IS I2C? (Inter-Integrated Circuit)
  I2C is a 2-wire communication protocol invented by Philips.
  It connects a "master" device (like a Raspberry Pi or Pico)
  to one or many "slave" devices (like the MPU6050 accelerometer).

  The 2 wires are:
    SDA — Serial Data Line  → carries actual bits (0 and 1)
    SCL — Serial Clock Line → controls timing (like a metronome)

  Both lines are "open-drain" — devices can only PULL them LOW.
  Pull-up resistors (4.7kΩ typical) keep lines HIGH when idle.

HOW BITS ARE SENT:
  • Data can only change on SDA when SCL is LOW
  • The receiver reads SDA when SCL is HIGH
  • I2C sends bits MSB first (Most Significant Bit first)

THIS FILE:
  1. Encodes sensor data into valid I2C byte packets
  2. Decodes those packets back to the original numbers
  3. Simulates NACK (slave not responding / error)
  4. Simulates Clock Stretching (slave saying "hold on!")
  5. Animates SDA + SCL waveforms live with matplotlib

v2.0 BRIDGE:
  In v2.0 you'll connect a real MPU6050 to a Pico via these exact
  SDA/SCL lines and use machine.I2C() to read the real sensor.
  Today you learn the protocol so hardware feels like old news.
"""

import struct           # built-in: packs Python ints → raw bytes (like C structs)
import numpy as np      # pip: array math and signal manipulation
import matplotlib.pyplot as plt           # pip: plotting library
import matplotlib.animation as animation  # for live/animated plots
import sys

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 1 — TIMING CONSTANTS
# Think of these as the "clock speed" of our simulated I2C bus.
# Real I2C runs at 100 kHz (standard) or 400 kHz (fast mode).
# Here we use sample counts instead of real time.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# How many array samples represent ONE half-bit period.
# Each bit = SAMPLES_PER_HALF_BIT samples of SCL LOW
#           + SAMPLES_PER_HALF_BIT samples of SCL HIGH
SAMPLES_PER_HALF_BIT = 8     # ← increase for slower/clearer animation

# Extra samples the slave HOLDS SCL low during clock stretching.
# Real slaves do this when they need more time to prepare data.
CLOCK_STRETCH_SAMPLES = 24


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 2 — LOW-LEVEL SIGNAL BUILDERS
# These functions append sample values to sda[] and scl[] lists.
# Think of each list as a timeline: index = time, value = 0 or 1.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _samples(sda_list, scl_list, sda_val, scl_val, count):
    """
    Append `count` identical samples to both signal timelines.
    sda_val / scl_val must be 0 (LOW) or 1 (HIGH).

    Example: _samples(sda, scl, 1, 0, 8)
      → adds 8 time-steps where SDA=HIGH, SCL=LOW
    """
    sda_list.extend([sda_val] * count)   # repeat sda_val `count` times
    scl_list.extend([scl_val] * count)


def _i2c_start(sda, scl):
    """
    I2C START Condition:

      SDA: ─────╮
                │   ← SDA falls while SCL is HIGH
      SCL: ─────┘─── (then SCL also goes LOW, ready for data)

    Both lines start HIGH (bus is idle / free).
    SDA goes LOW first (while SCL stays HIGH) → this is the START signal.
    Then SCL goes LOW → transmission can begin.

    No device can mistake a data bit for a START because data bits only
    change while SCL is LOW (rule of I2C).
    """
    H = SAMPLES_PER_HALF_BIT

    # Idle state: both HIGH
    _samples(sda, scl, 1, 1, H)

    # START: SDA goes LOW while SCL stays HIGH ← THE MAGIC MOMENT
    _samples(sda, scl, 0, 1, H)

    # SCL goes LOW — bus is now "claimed" and ready for bit 7
    _samples(sda, scl, 0, 0, H)


def _i2c_stop(sda, scl):
    """
    I2C STOP Condition (opposite of START):

      SDA: ────╭────
               │    ← SDA rises while SCL is HIGH
      SCL: ────┘

    SCL goes HIGH first.
    Then SDA goes HIGH → STOP signal.
    After STOP, bus is free again (both lines HIGH, any master can START).
    """
    H = SAMPLES_PER_HALF_BIT

    # Make sure SDA is LOW coming into the stop sequence
    _samples(sda, scl, 0, 0, H)

    # SCL rises
    _samples(sda, scl, 0, 1, H)

    # STOP: SDA rises while SCL stays HIGH ← THE MAGIC MOMENT
    _samples(sda, scl, 1, 1, H)

    # Idle (bus free)
    _samples(sda, scl, 1, 1, H)


def _i2c_bit(sda, scl, bit_value):
    """
    Send exactly ONE bit on the I2C bus:

      Step 1: SCL is LOW → set SDA to our bit value
              (SDA changes are ONLY allowed when SCL is LOW)
      Step 2: SCL goes HIGH → receiver reads/samples SDA now
      Step 3: SCL goes LOW again → ready for next bit

    I2C is MSB-first, so bit 7 is sent before bit 0.
    bit_value must be 0 or 1.
    """
    H = SAMPLES_PER_HALF_BIT

    # Phase 1: SCL LOW, SDA = our bit
    _samples(sda, scl, bit_value, 0, H)

    # Phase 2: SCL HIGH — receiver samples SDA here
    _samples(sda, scl, bit_value, 1, H)


def _i2c_send_byte(sda, scl, byte_value, is_nack=False, do_clock_stretch=False):
    """
    Send one complete I2C byte (8 data bits + 1 ACK/NACK bit = 9 clocks).

    Byte structure on the wire:
      [D7][D6][D5][D4][D3][D2][D1][D0][ACK]
       ↑ MSB sent first                ↑ 9th clock

    ACK / NACK (Acknowledge / Not-Acknowledge):
      After the 8 data bits, the MASTER releases SDA (lets it float HIGH).
      The SLAVE device then either:
        • Pulls SDA LOW  → ACK  (bit=0) → "I received the byte, keep going!"
        • Lets SDA stay HIGH → NACK (bit=1) → "Error / done / not ready"

    Clock Stretching:
      Before the ACK clock pulse, a slow slave can HOLD SCL LOW.
      The master detects SCL being held LOW and simply waits.
      When the slave is ready, it releases SCL → master sees it go HIGH.
      This is like a "hold on, I need a moment" pause in the protocol.

    Parameters:
      byte_value      : integer 0-255 to send
      is_nack         : True → simulate a NACK on this byte's ACK bit
      do_clock_stretch: True → insert extra SCL LOW time before ACK

    Returns:
      0 if ACK'd, 1 if NACK'd
    """
    # ── Send 8 data bits, MSB (bit 7) first ──
    for bit_position in range(7, -1, -1):   # 7, 6, 5, 4, 3, 2, 1, 0
        bit = (byte_value >> bit_position) & 1   # extract single bit
        # Example: byte=0xA3 (10100011), bit_position=7 → bit=1
        #          byte=0xA3, bit_position=6 → bit=0 ... etc.
        _i2c_bit(sda, scl, bit)

    # ── Clock Stretching (optional, before ACK) ──
    if do_clock_stretch:
        # Slave holds SCL LOW for extra time (we simulate by extending LOW phase)
        # In real hardware: master detects SCL is stuck LOW and waits
        _samples(sda, scl, 0, 0, CLOCK_STRETCH_SAMPLES)

    # ── ACK / NACK bit (9th clock) ──
    # ACK = 0 (LOW, slave acknowledges)
    # NACK = 1 (HIGH, no acknowledgement)
    ack_bit = 1 if is_nack else 0
    _i2c_bit(sda, scl, ack_bit)

    return ack_bit   # 0=ACK, 1=NACK


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 3 — I2C ENCODER
# High-level class: takes address + data, builds full SDA/SCL arrays
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class I2CEncoder:
    """
    Builds the SDA and SCL signal arrays for a complete I2C transaction.

    A full I2C write transaction on the wire looks like:
      [START] [ADDR+W̄] [ACK] [DATA0] [ACK] [DATA1] [ACK] ... [STOP]

    The address byte (first byte after START):
      Bits [7:1] = 7-bit device address (e.g., 0x68 for MPU6050)
      Bit  [0]   = R/W̄ bit: 0=Write, 1=Read

    Example: Address 0x68, Write → first byte on bus = 0xD0 (11010000)
      0x68 = 1101000 in binary (7 bits)
      << 1 (shift left)   → 11010000 = 0xD0
      | 0 (OR with Write) → 11010000 = 0xD0

    Every device on the I2C bus sees the address byte.
    Only the device whose address matches will pull ACK LOW.
    """

    def encode(self,
               address,
               data_bytes,
               read=False,
               nack_at_byte=None,
               stretch_at_byte=None):
        """
        Build the complete I2C waveform for one transaction.

        Parameters:
          address       : 7-bit device address integer (e.g., 0x68)
          data_bytes    : list of ints 0–255 (the payload to send)
          read          : False=Write transaction, True=Read transaction
          nack_at_byte  : int or None
                          None   → all bytes ACK'd (normal)
                          -1     → NACK the address byte itself (device not present)
                          0,1,2… → NACK that data byte index
          stretch_at_byte : int or None
                          None   → no clock stretching
                          -1     → stretch after address byte
                          0,1,2… → stretch after that data byte index

        Returns:
          sda    (list of 0/1) — data line samples
          scl    (list of 0/1) — clock line samples
          events (list of (sample_idx, label)) — for plot annotations
        """
        sda = []    # will grow sample by sample
        scl = []
        events = []  # (sample_index, label_string) for the plot

        def mark(label):
            """Record a named event at the current sample position."""
            events.append((len(sda), label))

        # ── 1. START condition ──
        mark("START")
        _i2c_start(sda, scl)

        # ── 2. Address byte ──
        # Combine 7-bit address with R/W bit into one byte
        addr_byte = (address << 1) | (1 if read else 0)
        rw_str = "R" if read else "W"
        mark(f"ADDR\n0x{address:02X}+{rw_str}")

        addr_is_nack = (nack_at_byte == -1)          # NACK address itself?
        addr_stretch = (stretch_at_byte == -1)       # stretch after address?

        if addr_stretch:
            mark("CLK\nSTRETCH")

        _i2c_send_byte(sda, scl, addr_byte,
                       is_nack=addr_is_nack,
                       do_clock_stretch=addr_stretch)

        mark("NACK" if addr_is_nack else "ACK")

        # If address got NACK'd, no device responded — bail out early
        if addr_is_nack:
            mark("STOP")
            _i2c_stop(sda, scl)
            return sda, scl, events

        # ── 3. Data bytes ──
        for i, byte_val in enumerate(data_bytes):
            mark(f"DATA[{i}]\n0x{byte_val:02X}")

            byte_is_nack = (nack_at_byte == i)
            byte_stretch = (stretch_at_byte == i)

            if byte_stretch:
                mark("CLK\nSTRETCH")

            _i2c_send_byte(sda, scl, byte_val,
                           is_nack=byte_is_nack,
                           do_clock_stretch=byte_stretch)

            mark("NACK" if byte_is_nack else "ACK")

            # NACK in the middle means slave is aborting → stop now
            if byte_is_nack:
                mark("STOP")
                _i2c_stop(sda, scl)
                return sda, scl, events

        # ── 4. STOP condition ──
        mark("STOP")
        _i2c_stop(sda, scl)

        return sda, scl, events


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 4 — I2C DECODER
# Reads back SDA/SCL arrays and recovers address + data bytes.
# This is what the slave device's hardware does automatically.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class I2CDecoder:
    """
    Decodes SDA/SCL signal arrays back into bytes.

    Strategy:
      1. Find the START condition (SDA falls while SCL is HIGH)
      2. For each bit: detect SCL rising edge → sample SDA in middle of HIGH
      3. Group every 9 bits into [8 data bits + 1 ACK bit]
      4. First group → address + R/W bit
      5. Subsequent groups → data bytes
      6. Stop at STOP condition or when array ends
    """

    def decode(self, sda, scl):
        """
        Decode a complete I2C transaction.

        Returns a dict with keys:
          address    : int — decoded 7-bit address
          rw_bit     : 0=Write, 1=Read
          data_bytes : list of decoded data byte values
          acks       : list of "ACK"/"NACK" strings, one per byte
          had_nack   : True if any NACK was encountered
          raw_bits   : flat list of all sampled bits (for debugging)
        """
        H = SAMPLES_PER_HALF_BIT

        # ── Step 1: Find the START condition ──
        # START = SDA transitions HIGH→LOW while SCL is HIGH
        start_found = False
        i = 0
        while i < len(sda) - 1:
            if (scl[i] == 1 and        # SCL is HIGH
                sda[i] == 1 and        # SDA was HIGH
                sda[i + 1] == 0 and    # SDA going LOW
                scl[i + 1] == 1):      # SCL stays HIGH
                start_found = True
                break
            i += 1

        if not start_found:
            return {"error": "No START condition found in signal"}

        # ── Step 2: Collect bits by sampling at SCL rising edges ──
        # A rising edge is where scl[i]=0 and scl[i+1]=1.
        # STOP detection: SDA rises (0→1) WHILE SCL is HIGH — this only
        # happens during STOP (data bits only change when SCL is LOW).
        bits = []
        while i < len(sda) - 1:
            # Check STOP first (SDA HIGH while SCL HIGH)
            if (scl[i] == 1 and sda[i] == 0 and
                    sda[i + 1] == 1 and scl[i + 1] == 1):
                break    # STOP detected

            # SCL rising edge → sample SDA mid-HIGH
            if scl[i] == 0 and scl[i + 1] == 1:
                sample_pos = min(i + H // 2 + 1, len(sda) - 1)
                bits.append(sda[sample_pos])

            i += 1

        if len(bits) < 9:
            return {"error": f"Too few bits ({len(bits)}) — signal too short"}

        # ── Step 3: Parse bits into bytes ──
        # Every 9 bits = 8 data bits + 1 ACK bit
        results = {
            "address": None,
            "rw_bit": None,
            "data_bytes": [],
            "acks": [],
            "had_nack": False,
            "raw_bits": bits
        }

        bit_idx = 0
        byte_count = 0

        while bit_idx + 8 <= len(bits):
            # Extract 8 data bits
            byte_bits = bits[bit_idx : bit_idx + 8]

            # Extract ACK bit (9th bit, right after the 8 data bits)
            ack_idx = bit_idx + 8
            ack_bit = bits[ack_idx] if ack_idx < len(bits) else 1  # default NACK if missing

            # Reconstruct byte value from bits (MSB first)
            # Example: bits=[1,0,1,0,0,0,1,1] → 10100011 = 0xA3 = 163
            byte_val = 0
            for b in byte_bits:
                byte_val = (byte_val << 1) | b   # shift left and OR the next bit

            if byte_count == 0:
                # First byte = 7-bit address + R/W bit
                results["address"] = byte_val >> 1    # upper 7 bits
                results["rw_bit"]  = byte_val & 1     # LSB (lowest bit)
            else:
                results["data_bytes"].append(byte_val)

            ack_label = "NACK" if ack_bit == 1 else "ACK"
            results["acks"].append(ack_label)

            if ack_bit == 1:
                # NACK means transfer is being terminated
                results["had_nack"] = True
                break

            bit_idx += 9    # advance past this byte (8 bits) + its ACK (1 bit)
            byte_count += 1

        return results


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 5 — SENSOR DATA PACKING (MPU6050 format)
# The MPU6050 accelerometer sends 16-bit signed integers.
# struct.pack converts Python ints to raw bytes exactly like C.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def pack_sensor_data(accel_x, accel_y, accel_z, temp):
    """
    Pack 4 sensor readings into 8 bytes using big-endian 16-bit integers.

    struct.pack format string '>hhhh':
      '>' = big-endian byte order (MSB byte first — matches I2C convention)
      'h' = signed short (16-bit integer, range -32768 to 32767)
      4×h = 4 values × 2 bytes each = 8 bytes total

    MPU6050 real register layout (consecutive registers):
      Reg 0x3B–0x3C : ACCEL_XOUT_H, ACCEL_XOUT_L
      Reg 0x3D–0x3E : ACCEL_YOUT_H, ACCEL_YOUT_L
      Reg 0x3F–0x40 : ACCEL_ZOUT_H, ACCEL_ZOUT_L
      Reg 0x41–0x42 : TEMP_OUT_H,   TEMP_OUT_L

    Returns: list of 8 integers (0–255 each)
    """
    raw_bytes = struct.pack('>hhhh', accel_x, accel_y, accel_z, temp)
    return list(raw_bytes)   # convert bytes object → plain Python list


def unpack_sensor_data(byte_list):
    """
    Reverse of pack_sensor_data.
    Takes a list of 8 bytes, returns (accel_x, accel_y, accel_z, temp).

    struct.unpack is the mirror of struct.pack.
    It reads the byte pattern and reconstructs the original integers.
    """
    if len(byte_list) < 8:
        return None, None, None, None
    raw = bytes(byte_list[:8])    # take exactly 8 bytes
    return struct.unpack('>hhhh', raw)   # returns a tuple of 4 ints


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 6 — ANIMATED WAVEFORM PLOT
# Uses matplotlib.animation.FuncAnimation to draw SDA+SCL over time.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def animate_i2c(sda, scl, events, title="I2C Waveform", decoded_info=None):
    """
    Animate the SDA and SCL signal arrays as a live waveform plot.

    How FuncAnimation works:
      1. You give it a list of "frames" (just numbers in our case)
      2. For each frame it calls your update() function
      3. update() modifies plot objects (lines, text, etc.)
      4. matplotlib redraws the figure
      5. Repeat with interval=N milliseconds between frames

    We pre-compute ALL samples first, then "reveal" them frame by frame.
    This is much simpler than computing samples on the fly.

    Parameters:
      sda          : complete SDA signal list
      scl          : complete SCL signal list
      events       : list of (sample_index, label) for annotations
      title        : plot window title
      decoded_info : dict from I2CDecoder.decode() — shown as sidebar text
    """
    total_samples = len(sda)

    # numpy array for the x-axis (just 0, 1, 2, 3, ... N)
    time_axis = np.arange(total_samples)

    # ── Figure and subplots ──
    # 2 subplots stacked vertically, sharing the same x-axis
    fig, (scl_ax, sda_ax) = plt.subplots(2, 1, figsize=(15, 6), sharex=True)
    fig.patch.set_facecolor('#0d1117')   # dark GitHub-style background

    fig.suptitle(title, color='#58a6ff', fontsize=13, fontweight='bold', y=0.98)

    # Style both subplots the same way
    for ax, ylabel, color in [
        (scl_ax, "SCL\n(Clock)",  '#f0883e'),   # orange for clock
        (sda_ax, "SDA\n(Data)",   '#3fb950'),    # green for data
    ]:
        ax.set_facecolor('#161b22')
        ax.set_ylim(-0.4, 1.8)        # y range: 0 = LOW, 1 = HIGH, 1.5 for labels
        ax.set_yticks([0, 1])
        ax.set_yticklabels(["0\n(LOW)", "1\n(HIGH)"], color='#8b949e', fontsize=7)
        ax.set_ylabel(ylabel, color=color, fontsize=9, rotation=0,
                      labelpad=40, va='center')
        ax.tick_params(colors='#8b949e', labelsize=8)
        for spine in ax.spines.values():
            spine.set_edgecolor('#30363d')
        ax.grid(axis='y', color='#21262d', linewidth=0.8, linestyle='--')
        ax.axhline(0, color='#30363d', linewidth=0.5)
        ax.axhline(1, color='#30363d', linewidth=0.5)

    sda_ax.set_xlabel("Sample Index  (← earlier ··· later →)",
                       color='#8b949e', fontsize=8)

    # ── Line objects (start empty, filled in by update()) ──
    # plt.step() draws a staircase / digital waveform (no diagonals)
    scl_line, = scl_ax.step([], [], where='post',
                             color='#f0883e', linewidth=1.8, label='SCL')
    sda_line, = sda_ax.step([], [], where='post',
                             color='#3fb950', linewidth=1.8, label='SDA')

    # ── Clock stretching highlight (fill region) ──
    # We'll identify SCL LOW stretches longer than normal and shade them
    stretch_patches = []

    # ── Progress label ──
    progress_txt = scl_ax.text(
        0.99, 1.10, '',
        transform=scl_ax.transAxes, ha='right', va='top',
        color='#8b949e', fontsize=8, fontfamily='monospace'
    )

    # ── Event annotation tracking (so we don't re-draw them) ──
    drawn_events = set()     # set of event indices already annotated

    # ── How many samples to reveal per frame ──
    # Fewer frames = faster animation. ~180 frames is smooth enough.
    CHUNK = max(1, total_samples // 180)
    # Build the list of frame "endpoints": [0, CHUNK, 2*CHUNK, ..., total]
    frame_list = list(range(0, total_samples, CHUNK)) + [total_samples]

    def update(n):
        """
        Called by FuncAnimation for each frame.
        `n` = number of samples to show this frame.
        Returns the modified artists (required by blit=False mode).
        """
        if n == 0:
            return scl_line, sda_line

        # Slice up to n samples
        x = time_axis[:n]
        scl_line.set_data(x, scl[:n])
        sda_line.set_data(x, sda[:n])

        # Slide the x-axis window
        scl_ax.set_xlim(0, total_samples + 5)
        sda_ax.set_xlim(0, total_samples + 5)

        # ── Draw event annotations as we reach them ──
        for (ev_idx, ev_label) in events:
            if ev_idx <= n and ev_idx not in drawn_events:
                drawn_events.add(ev_idx)

                # Dashed vertical line on both subplots at this event
                for ax in (scl_ax, sda_ax):
                    ax.axvline(ev_idx, color='#6e7681',
                               linewidth=0.8, linestyle='--', alpha=0.7)

                # Text label on the SCL plot (top)
                scl_ax.text(ev_idx + 1, 1.55, ev_label,
                            rotation=0, fontsize=6.5,
                            color='#e3b341',        # yellow-ish
                            va='bottom', ha='left',
                            clip_on=True,
                            bbox=dict(facecolor='#1c2128', edgecolor='none',
                                      pad=1, alpha=0.8))

        # ── Shade clock-stretch regions ──
        # A clock-stretch is an unusually long SCL LOW period.
        # We detect it by looking for runs of 0s in SCL longer than normal.
        normal_low = SAMPLES_PER_HALF_BIT       # expected LOW half-period
        stretch_threshold = normal_low * 2      # longer than this = stretch

        # Find runs of SCL=0 and mark long ones
        scl_arr = np.array(scl[:n])
        in_low = False
        low_start = 0
        for k in range(len(scl_arr)):
            if scl_arr[k] == 0 and not in_low:
                in_low = True
                low_start = k
            elif scl_arr[k] == 1 and in_low:
                in_low = False
                low_len = k - low_start
                if low_len > stretch_threshold:
                    # Shade this region blue on both plots
                    tag = f"stretch_{low_start}"
                    if tag not in drawn_events:
                        drawn_events.add(tag)
                        for ax in (scl_ax, sda_ax):
                            ax.axvspan(low_start, k,
                                       color='#58a6ff', alpha=0.12,
                                       label='clock stretch' if ax is scl_ax else '')

        # Update progress text
        pct = int(100 * n / total_samples)
        progress_txt.set_text(f"{pct}%  {n}/{total_samples} samples")

        return scl_line, sda_line

    # ── Run the animation ──
    ani = animation.FuncAnimation(
        fig,
        update,
        frames=frame_list,
        interval=25,        # milliseconds between frames
        blit=False,         # blit=True is faster but causes issues on macOS
        repeat=False        # don't loop after finishing
    )

    # ── Decoded Info Panel (text sidebar) ──
    if decoded_info:
        lines = ["── Decoded ──"]
        if "error" in decoded_info:
            lines.append(f"  Error:\n  {decoded_info['error']}")
        else:
            a = decoded_info.get("address", "?")
            rw = "READ" if decoded_info.get("rw_bit") else "WRITE"
            lines.append(f"  Addr: 0x{a:02X} ({rw})")
            acks = decoded_info.get("acks", [])
            for i, (bv, ack) in enumerate(
                zip(decoded_info.get("data_bytes", []),
                    acks[1:] if len(acks) > 1 else acks)
            ):
                lines.append(f"  [{i}] 0x{bv:02X}  {ack}")
            if decoded_info.get("had_nack"):
                lines.append("")
                lines.append("  ⚠ NACK detected!")
                lines.append("  Transfer aborted.")
            else:
                lines.append("")
                lines.append("  ✓ All ACK'd")

        # Place info text on the left margin of the figure
        fig.text(0.005, 0.50, "\n".join(lines),
                 transform=fig.transFigure,
                 fontsize=7.5, color='#c9d1d9',
                 fontfamily='monospace', va='center',
                 bbox=dict(facecolor='#21262d', edgecolor='#30363d',
                           boxstyle='round,pad=0.6', alpha=0.95))

    plt.tight_layout(rect=[0.13, 0.0, 1.0, 0.95])
    plt.show()

    return ani   # keep a reference so the animation doesn't get garbage-collected


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SECTION 7 — MAIN: Wire everything together
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    print("=" * 62)
    print("  I2C Playground — Day 19")
    print("  Simulating MPU6050 accelerometer I2C communication")
    print("=" * 62)

    # ─── Device address ───────────────────────────────────────────
    # MPU6050 default I2C address when pin AD0 is pulled LOW.
    # When AD0 is HIGH it becomes 0x69 (lets you put 2 on one bus!)
    MPU6050_ADDR = 0x68
    print(f"\nDevice address: 0x{MPU6050_ADDR:02X} (MPU6050 accelerometer)")

    # ─── Simulated sensor readings ────────────────────────────────
    # At ±2g sensitivity, 1g = 16384 LSB (raw ADC counts).
    # These values simulate the sensor sitting flat on a table:
    #   X ≈ 0g,  Y ≈ 0g,  Z ≈ 1g (gravity pulling straight down)
    accel_x =   1024    # ~0.06g (slight tilt)
    accel_y =  -512     # ~-0.03g (slight tilt)
    accel_z =  16000    # ~0.98g (nearly 1g, good!)
    temp_raw =   340    # MPU6050 temp formula: (raw / 340) + 36.53 °C

    print(f"\n{'─'*40}")
    print("  Simulated MPU6050 Sensor Values")
    print(f"{'─'*40}")
    print(f"  Accel X : {accel_x:6d}  raw  ≈ {accel_x/16384:.3f} g")
    print(f"  Accel Y : {accel_y:6d}  raw  ≈ {accel_y/16384:.3f} g")
    print(f"  Accel Z : {accel_z:6d}  raw  ≈ {accel_z/16384:.3f} g")
    print(f"  Temp    : {temp_raw:6d}  raw  ≈ {temp_raw/340+36.53:.1f} °C")

    # ─── Pack sensor values into bytes ────────────────────────────
    # struct.pack turns Python integers into a bytes sequence.
    # '>hhhh' = big-endian, 4 signed 16-bit integers = 8 bytes total.
    data_bytes = pack_sensor_data(accel_x, accel_y, accel_z, temp_raw)

    print(f"\n  Packed into {len(data_bytes)} bytes:")
    hex_str = " ".join(f"0x{b:02X}" for b in data_bytes)
    print(f"  [{hex_str}]")

    # ─── Create encoder and decoder ───────────────────────────────
    encoder = I2CEncoder()
    decoder = I2CDecoder()

    # ══════════════════════════════════════════════════════════════
    # SCENARIO 1 — Normal I2C write (every byte gets ACK'd)
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'═'*62}")
    print("  SCENARIO 1 — Normal I2C Write (all ACK)")
    print(f"{'═'*62}")

    sda_ok, scl_ok, events_ok = encoder.encode(
        address=MPU6050_ADDR,
        data_bytes=data_bytes,
        read=False,
        nack_at_byte=None,      # no NACK → happy path
        stretch_at_byte=None    # no clock stretching
    )

    # Decode and verify round-trip
    decoded_ok = decoder.decode(sda_ok, scl_ok)

    if "error" not in decoded_ok:
        print(f"  Decoded address : 0x{decoded_ok['address']:02X}")
        print(f"  R/W bit         : {'READ' if decoded_ok['rw_bit'] else 'WRITE'}")

        recovered = decoded_ok["data_bytes"]
        print(f"  Decoded bytes   : {[f'0x{b:02X}' for b in recovered]}")

        ax, ay, az, tmp = unpack_sensor_data(recovered)
        print(f"  Recovered X={ax}, Y={ay}, Z={az}, T={tmp}")

        match = (ax == accel_x and ay == accel_y and
                 az == accel_z and tmp == temp_raw)
        print(f"  Round-trip check: {'✓  PASS — encoder ↔ decoder match!' if match else '✗  FAIL'}")
    else:
        print(f"  Decode error: {decoded_ok['error']}")

    # ══════════════════════════════════════════════════════════════
    # SCENARIO 2 — NACK simulation
    # Slave device returns NACK on the 2nd data byte (index=1).
    # This simulates: device not ready, buffer full, or wrong data.
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'═'*62}")
    print("  SCENARIO 2 — NACK Simulation (slave aborts at byte 1)")
    print(f"{'═'*62}")
    print("  Imagine: slave's receive buffer is full, it signals NACK.")

    sda_nack, scl_nack, events_nack = encoder.encode(
        address=MPU6050_ADDR,
        data_bytes=data_bytes,
        read=False,
        nack_at_byte=1,         # ← NACK the 2nd data byte (index 1)
        stretch_at_byte=None
    )

    decoded_nack = decoder.decode(sda_nack, scl_nack)
    print(f"  Transfer had NACK : {decoded_nack.get('had_nack', False)}")
    print(f"  Bytes before NACK : {decoded_nack.get('data_bytes', [])}")
    print(f"  ACK sequence      : {decoded_nack.get('acks', [])}")

    # ══════════════════════════════════════════════════════════════
    # SCENARIO 3 — Clock Stretching
    # Slave holds SCL LOW after receiving byte 0, saying "wait for me".
    # This simulates: slow EEPROM write, slow sensor calculation, etc.
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'═'*62}")
    print("  SCENARIO 3 — Clock Stretching (slave pauses after byte 0)")
    print(f"{'═'*62}")
    print("  Imagine: slave needs time to process byte 0 before accepting byte 1.")

    sda_str, scl_str, events_str = encoder.encode(
        address=MPU6050_ADDR,
        data_bytes=data_bytes,
        read=False,
        nack_at_byte=None,
        stretch_at_byte=0       # ← slave stretches clock after 1st data byte
    )

    decoded_str = decoder.decode(sda_str, scl_str)
    stretch_ok = not decoded_str.get("had_nack", False)
    print(f"  Transfer completed : {stretch_ok}")
    print(f"  Decoded bytes      : {[f'0x{b:02X}' for b in decoded_str.get('data_bytes', [])]}")

    # Print byte-bit breakdown for educational purposes
    print(f"\n{'─'*62}")
    print("  BIT-LEVEL BREAKDOWN of first byte in Scenario 1:")
    print(f"{'─'*62}")
    first_byte = data_bytes[0]
    bits_str = format(first_byte, '08b')   # '08b' = 8-digit binary string
    print(f"  Byte value: 0x{first_byte:02X} = {first_byte:3d} decimal = {bits_str} binary")
    print(f"  Bit order on wire (MSB first):")
    for i, bit in enumerate(bits_str):
        pos = 7 - i
        note = "(MSB)" if pos == 7 else ("(LSB)" if pos == 0 else "     ")
        print(f"    Clock {i+1}: bit[{pos}] = {bit}  {note}")

    # ─── Choose which scenario to animate ────────────────────────
    print(f"\n{'═'*62}")
    print("  ANIMATION MENU — Choose a scenario to visualize:")
    print("    1 = Normal write (all ACK)           ← great for screen recording")
    print("    2 = NACK simulation                  ← shows error handling")
    print("    3 = Clock stretching                 ← shows slave pausing master")
    print(f"{'═'*62}")

    try:
        raw = input("  Enter 1, 2, or 3  [default=1]: ").strip()
        choice = int(raw) if raw else 1
    except (ValueError, EOFError):
        choice = 1

    scenarios = {
        1: (sda_ok,   scl_ok,   events_ok,   "Scenario 1 — Normal I2C Write (MPU6050)", decoded_ok),
        2: (sda_nack, scl_nack, events_nack, "Scenario 2 — NACK Simulation",            decoded_nack),
        3: (sda_str,  scl_str,  events_str,  "Scenario 3 — Clock Stretching",           decoded_str),
    }

    if choice not in scenarios:
        print("  Invalid choice — defaulting to 1")
        choice = 1

    sda, scl, evts, plot_title, dec_info = scenarios[choice]
    print(f"\n  Rendering {len(sda)} samples…  (close the plot window to exit)")
    print("  Tip: Full-screen the window for your screen recording!\n")

    ani = animate_i2c(sda, scl, evts,
                      title=plot_title,
                      decoded_info=dec_info)


# ── Entry point ──
# This block only runs when you execute this file directly.
# It does NOT run if another file does `import Day19_i2c_playground`.
if __name__ == "__main__":
    main()