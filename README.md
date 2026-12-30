# 🎮 Roblox Character Detector & Aim Assistant (Vibe Coded)

> К сожалению, этого описания пока нет на русском. Его можно перевести самостоятельно, например встроенным переводчиком браузера.

> **Disclaimer:** Total vibe coding project. It works poorly and may contain errors, but occasionally shows some actual results! 🚀

Real-time Roblox character detection and automated aim/triggerbot assistant powered by YOLO (YOLO26 models), Windows Graphics Capture (WGC), and PyWin32.

---

## ✨ Features

- **🎯 Headshot Aimbot (Mode 1 - RMB)**: Hold Right Mouse Button (RMB / ПКМ) to snap mouse to the target's head and press `Q`.
- **🤖 Full Auto-Aim (Mode 2 - Auto)**: Continuously searches for players, snaps to their head, and presses `Q`.
- **⚡ Triggerbot (Mode 3 - Center Crosshair)**: Zero mouse movement. Fires `Q` instantly whenever a player passes through your center crosshair.
- **🖥️ Multi-Monitor Auto-Select**: Automatically selects your highest resolution display (e.g. 2560x1440).
- **🛡️ Knife & Weapon Filter**: Filters out false positives (knives, weapons, UI icons) based on aspect ratio and bounding box geometry.
- **🎯 Per-Monitor DPI Awareness V2**: Handles 150% Windows DPI scaling without coordinate drift.

---

## 🕹️ Working Modes & Controls

Switch modes on the fly during gameplay using **`1`**, **`2`**, **`3`** (or **`F1`**, **`F2`**, **`F3`**):

| Key | Mode | Description |
|---|---|---|
| **`1` / `F1`** | **Mode 1 (RMB Aim)** | Hold Right Mouse Button -> Snaps to nearest player head + presses `Q` |
| **`2` / `F2`** | **Mode 2 (Auto Search)** | Automatically snaps to player heads on screen + presses `Q` |
| **`3` / `F3`** | **Mode 3 (Triggerbot)** | Fires `Q` automatically when crosshair is over a player |

- **`Esc`** or **`q`**: Exit application.

---

## 🧠 Available YOLO Models (`models/`)

| Flag | Model | Resolution | Precision (mAP50) | Description |
|---|---|---|---|---|
| `--model rabbit` | 🐇 Rabbit | **640px** | **64.4%** | **Fastest (Default)** — Ultra-high FPS (~5-10ms) |
| `--model cheetah` | 🐆 Cheetah | **1280px** | **74.7%** | Balanced speed & precision |
| `--model horse` | 🐎 Horse | **1024px** | **68.5%** | Medium stability model |
| `--model orca` | 🐋 Orca | **1536px** | **79.0%** | **Max Precision** — Best for long range & zero false positives |

---

## 🚀 Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Run Application
Make sure Roblox is running (Windowed or Borderless recommended):

```bash
python detect_screen.py
```

### Options
```bash
# Run with Triggerbot active by default
python detect_screen.py --mode 3

# Run with maximum precision Orca model
python detect_screen.py --model orca
```

---

## 🛠️ CLI Options

| Argument | Default | Description |
|---|---|---|
| `--mode` | `1` | Mode: `1` (RMB + Q), `2` (Full Auto + Q), `3` (Triggerbot Q) |
| `--model` | `rabbit` | Model: `rabbit` (fastest), `cheetah`, `orca` (max accuracy), `horse` |
| `--conf` | `0.30` | Confidence threshold |
| `--aim-height` | `0.12` | Aim height (0.12 = head, 0.25 = chest, 0.5 = center) |
| `--window` | `none` | Capture window title ('Roblox') or 'none' (auto highest resolution display) |
| `--sens` | `0.2` | Mouse sensitivity multiplier for 3D camera aim |

---

## ⚠️ Requirements

- Windows 10/11
- Python 3.10+
- PyTorch with CUDA support (recommended for GPU acceleration)

---
*Created as a vibe code experiment.*
