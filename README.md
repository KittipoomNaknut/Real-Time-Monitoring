<div align="center">

# LivePlot

**กราฟ real-time ที่เขียนง่ายแบบ matplotlib แต่เร็วระดับงาน streaming**

รับข้อมูลหลักล้านจุดต่อวินาทีจาก thread ไหนก็ได้ · วาดลื่น 60 FPS · zone, alarm, history, log, เว็บ ครบในตัว

[![CI](https://github.com/KittipoomNaknut/Real-Time-Monitoring/actions/workflows/ci.yml/badge.svg)](https://github.com/KittipoomNaknut/Real-Time-Monitoring/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20(X11%20%2F%20Wayland)-555)
![Dependencies](https://img.shields.io/badge/deps-numpy%20%2B%20opencv-informational)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

<img src="docs/images/hero.gif" alt="LivePlot dashboard แบบเคลื่อนไหว: อุณหภูมิวิ่งเข้า zone high พร้อม marker และกราฟ flow เทียบ setpoint" width="100%">

</div>

```python
from live_plot import LivePlot

plot = LivePlot()
while True:
    if plot.step(read_sensor()):   # วาด + แสดง + รับปุ่ม ในบรรทัดเดียว
        break                      # กด Q เพื่อออก
```

---

## ทำไมต้อง LivePlot

| | |
|---|---|
| ⚡ **เร็วจริง** | `push()` รับ batch ได้ ~386 ล้าน sample/วินาที, ค่าเดี่ยว ~1 ล้าน/วินาที · วาด 8 เส้น × 200,000 จุด ใน ~13 ms |
| 🧵 **Thread-safe** | producer กี่ thread ก็ได้ เรียก `push()` ได้ทุกความถี่ หน้าจอวาดแยกที่ target FPS ไม่หน่วงกัน |
| 📈 **ข้อมูลหนาแน่นก็ชัด** | จุดเกินความกว้างจอจะถูกย่อเป็นแถบ min/max ต่อ pixel spike ไม่หายแม้ข้อมูลเป็นแสน |
| 🚦 **พร้อมงาน monitor** | zone สีตามสถานะ, threshold + alarm (hysteresis/delay), ตรวจสัญญาณหาย, event marker, การ์ดสถิติ |
| 🕰️ **ย้อนดูได้** | ลากเมาส์ย้อนหลัง, ลากขวาเพื่อซูม, แกนเวลาจริง HH:MM:SS ขณะข้อมูลใหม่ยังไหลเข้า |
| 💾 **บันทึกครบ** | log CSV ต่อเนื่องพร้อม rotate, export CSV, screenshot, วิดีโอ |
| 🔌 **ต่อข้อมูลได้ทันที** | UDP / Serial / MQTT สำเร็จรูป รองรับ CSV, `key=value`, JSON |
| 🌐 **ดูผ่านเว็บ** | `plot.serve(8080)` เปิดดูจากมือถือได้ ไม่ต้องลงอะไรเพิ่ม ทำงานแบบ headless ได้ |
| 🖥️ **คมทุกจอ** | ตรวจ HiDPI อัตโนมัติ (125–200%) · Windows และ Linux รวม Wayland |
| 🪶 **เบา** | dependency แค่ `numpy` + `opencv-python` |

---

## สารบัญ

- [ติดตั้ง](#ติดตั้ง)
- [เริ่มต้นใน 1 นาที](#เริ่มต้นใน-1-นาที)
- [แนวคิดหลัก: รับข้อมูล ≠ วาด](#แนวคิดหลัก-รับข้อมูล--วาด)
- **คู่มือการใช้งาน**
  [1. ส่งข้อมูล](#1-ส่งข้อมูล-push--refresh--show) ·
  [2. แกนเวลา](#2-แกน-x-เป็นเวลา) ·
  [3. หลายเส้น](#3-หลายเส้นและการตั้งค่าเส้น) ·
  [4. Dashboard](#4-หลายกราฟในหน้าต่างเดียว-dashboard) ·
  [5. แกน Y](#5-ควบคุมแกน-y) ·
  [6. Zone](#6-zone-สีตามสถานะ) ·
  [7. Threshold & Alarm](#7-threshold--alarm) ·
  [8. สัญญาณหาย](#8-ตรวจจับสัญญาณหาย-stale) ·
  [9. Marker](#9-event-marker) ·
  [10. สถิติ](#10-การ์ดสถิติ) ·
  [11. History](#11-ย้อนดูข้อมูล-history) ·
  [12. Log](#12-บันทึกลงไฟล์ต่อเนื่อง-logging) ·
  [13. Export / ภาพ / วิดีโอ](#13-export-csv-screenshot-วิดีโอ) ·
  [14. แหล่งข้อมูล](#14-ต่อแหล่งข้อมูล-udp--serial--mqtt) ·
  [15. เว็บ](#15-ดูผ่านเว็บ--มือถือ) ·
  [16. Theme](#16-theme) ·
  [17. HiDPI](#17-จอ-hidpi) ·
  [18. ใช้ร่วมกับ OpenCV](#18-ใช้ร่วมกับ-opencv-ของคุณเอง)
- [ปุ่มลัดและเมาส์](#ปุ่มลัดและเมาส์)
- [API Reference](#api-reference)
- [ประสิทธิภาพ](#ประสิทธิภาพ)
- [ตัวอย่างงานจริง](#ตัวอย่างงานจริง)
- [แก้ปัญหา & FAQ](#แก้ปัญหา--faq)
- [พัฒนาต่อ](#พัฒนาต่อ)
- [ผู้พัฒนาและการติดต่อ](#ผู้พัฒนาและการติดต่อ)
- [สัญญาอนุญาต](#สัญญาอนุญาต)

---

## ติดตั้ง

```bash
pip install git+https://github.com/KittipoomNaknut/Real-Time-Monitoring.git
```

ส่วนเสริม (ติดตั้งเฉพาะที่ใช้):

```bash
pip install "live-plot[serial] @ git+https://github.com/KittipoomNaknut/Real-Time-Monitoring.git"   # sources.serial() → pyserial
pip install "live-plot[mqtt] @ git+https://github.com/KittipoomNaknut/Real-Time-Monitoring.git"     # sources.mqtt()   → paho-mqtt
```

ต้องการ Python 3.10+ · ทดสอบใน CI บน Ubuntu และ Windows × Python 3.10 / 3.13

ลอง demo ได้ทันที:

```bash
python -m live_plot                   # เมนู demo (default: หลายเส้น)
python -m live_plot.demo stream       # producer thread 10 kHz + show()
python -m live_plot.demo dashboard    # 2×2 subplots + แกนเวลา + alarm
```

<details>
<summary>demo ทั้งหมด</summary>

| คำสั่ง | แสดงอะไร |
|---|---|
| `python -m live_plot.demo single` | sine wave เส้นเดียว |
| `python -m live_plot.demo multi` | 3 waveforms |
| `python -m live_plot.demo auto` | auto-scale |
| `python -m live_plot.demo theme` | สลับ theme ด้วยปุ่ม T |
| `python -m live_plot.demo stress` | 8 เส้น (benchmark) |
| `python -m live_plot.demo stream` | producer thread 10 kHz + `show()` |
| `python -m live_plot.demo dashboard` | 2×2 subplots + แกนเวลา + alarm |

</details>

---

## เริ่มต้นใน 1 นาที

**แบบง่ายที่สุด**: loop เดียว ทำทุกอย่าง

```python
from live_plot import LivePlot, PlotConfig

plot = LivePlot(PlotConfig(title="Sensor", y_min=0, y_max=100))
while True:
    if plot.step(read_sensor()):      # คืน True เมื่อผู้ใช้กด Q หรือปิดหน้าต่าง
        break
```

**แบบ streaming** (แนะนำสำหรับข้อมูลความถี่สูง): producer อยู่ thread ไหนก็ได้

```python
import threading
from live_plot import LivePlot, PlotConfig, AutoScaleMode

plot = LivePlot(PlotConfig(title="ADC", time_window=10, auto_scale=AutoScaleMode.AUTO))
plot.add_series("adc")

def producer():
    while True:
        plot.push("adc", read_batch())   # ค่าเดี่ยวหรือ numpy array ก็ได้

threading.Thread(target=producer, daemon=True).start()
plot.show()                               # block จนผู้ใช้กด Q (เหมือน plt.show())
```

**แบบ dashboard**: หลายกราฟ เหมือน `plt.subplots`

```python
from live_plot import subplots

dash, (temp, vib) = subplots(2, 1, titles=["Temperature", "Vibration"], time_window=10)
temp.add_series("t")
vib.add_series("x").add_series("y")
# thread ไหนก็ได้: temp.push("t", 25.3), vib.push("x", batch)
dash.show()
```

---

## แนวคิดหลัก: รับข้อมูล ≠ วาด

```mermaid
flowchart LR
    P1["producer thread(s)<br/>sensor · network · file"] -- "push() / push_all()<br/>ทุกความถี่, thread-safe" --> B[("ring buffer<br/>ต่อ series")]
    S["sources.udp / serial / mqtt"] --> B
    B --> A["alarm · stale · log<br/>(ทำตอนรับข้อมูล)"]
    B -- "ทุกเฟรม (target_fps)" --> R["Renderer<br/>decimate → วาด"]
    R --> W["หน้าต่าง OpenCV<br/>refresh() / show()"]
    R --> H["เว็บ MJPEG<br/>serve()"]
```

- **`push()`** เก็บข้อมูลลง ring buffer ทันที ไม่วาด ไม่ sleep เรียกจาก thread ไหนก็ได้ ทุกความถี่
- **การวาด** เกิดตามจังหวะ `target_fps` เท่านั้น ข้อมูลเข้ามาเร็วแค่ไหนก็ไม่ทำให้หน้าจอหน่วง
- **alarm, stale และ log** ตรวจตอนรับข้อมูล ทุก sample ถูกตรวจ ไม่ใช่แค่ sample ที่บังเอิญอยู่บนเฟรม
- GUI ของ OpenCV ต้องอยู่ใน **main thread** เสมอ: `step()`, `refresh()` และ `show()` เรียกจาก main thread เท่านั้น

---

## คู่มือการใช้งาน

### 1. ส่งข้อมูล: `push` / `refresh` / `show`

มี 3 รูปแบบ เลือกตามงาน:

| รูปแบบ | ใช้เมื่อ | เรียกอะไร |
|---|---|---|
| **Streaming** | ข้อมูลเร็ว, หลาย thread | `push()` ที่ไหนก็ได้ + `show()` (block) หรือ `refresh()` ใน loop ของคุณ |
| **All-in-one** | loop ง่ายๆ ค่าเดียวต่อรอบ | `step()` / `step_all()` (วาด + แสดง + รับปุ่ม + คุม FPS) |
| **Render only** | อยากได้ภาพไปทำต่อเอง | `update()` / `update_all()` คืน numpy image ไม่เปิดหน้าต่าง |

```python
plot.push(3.2)                        # series เริ่มต้น (สร้างให้อัตโนมัติ)
plot.push("temp", 3.2)                # series ที่ตั้งชื่อ
plot.push("temp", np_array)           # ทั้ง batch (vectorized เร็วมาก)
plot.push("temp", None)               # ค่าหาย → เส้นขาดตรงนั้น
plot.push("temp", values, t=times)    # timestamp ของคุณเอง (วินาที)
plot.push_all({"temp": 25.1, "hum": [40, 41, 42]})
```

ใน loop ของคุณเอง (ไม่อยาก block):

```python
while running:
    plot.push("adc", read())
    if plot.refresh():        # วาดเฉพาะเมื่อถึงเวลาเฟรม, ไม่เคย sleep
        break                 # True = ผู้ใช้กด Q / ปิดหน้าต่าง
```

> `None`, `NaN`, `inf` และค่าที่แปลงเป็นตัวเลขไม่ได้ จะเป็นช่องว่างในเส้น ไม่ทำให้โปรแกรมพัง

### 2. แกน X เป็นเวลา

```python
plot = LivePlot(PlotConfig(time_window=10))   # แสดง 10 วินาทีล่าสุด, ป้าย -10s … now
plot.push("temp", 25.3)                       # timestamp = time.time() อัตโนมัติ
plot.push("temp", values, t=timestamps)       # หรือส่งเอง (นาฬิกาไหนก็ได้ ขอให้เป็นวินาที)
```

- ไม่ตั้ง `time_window` → แกน X เป็นลำดับ sample (เส้นเต็มความกว้างเสมอ)
- ตั้ง `time_window` → `buffer_size` เริ่มต้นจะเป็น 100,000 (โหมด index คือ 200) ให้พอกับข้อมูลความถี่สูง
- หลาย series ที่ความถี่ต่างกันวางตรงเวลาจริงของมัน

### 3. หลายเส้นและการตั้งค่าเส้น

```python
from live_plot import SeriesConfig

plot.add_series("temp", SeriesConfig(label="Temperature °C"))
plot.add_series("set",  SeriesConfig(label="Setpoint", color=(0, 140, 255), show_dot=False))
plot.remove_series("set")
plot.clear("temp")        # ล้างข้อมูลเส้นเดียว · plot.clear() ล้างทั้งหมด
```

- `add_series()` คืน `plot` เอง จึงต่อกันได้: `plot.add_series("a").add_series("b")`
- ไม่ใส่สี → ได้สีจาก palette ของ theme ตามลำดับ (ผ่านการตรวจว่าคนตาบอดสีแยกได้) และเปลี่ยนตาม theme อัตโนมัติ
- สีเป็น **BGR** แบบ OpenCV เช่น `(0, 140, 255)` คือส้ม
- หัวกราฟแสดงชื่อ + ค่าล่าสุดของทุกเส้น (ปิดด้วย `show_legend=False` หรือ `SeriesConfig(show_value=False)`)
- ค่าที่สำคัญที่สุดแสดงเป็น **ตัวเลขใหญ่** มุมขวาบนได้: `PlotConfig(readout="dist", readout_unit="cm")`

### 4. หลายกราฟในหน้าต่างเดียว (Dashboard)

<img src="docs/images/hero.png" alt="Dashboard 2×2: อุณหภูมิพร้อม zone, vibration แบบแถบ min/max, pressure พร้อม threshold, flow เทียบ setpoint" width="100%">

```python
from live_plot import subplots, AutoScaleMode

dash, (temp, vib, pres, flow) = subplots(
    2, 2,
    titles=["Boiler temperature °C", "Vibration g", "Line pressure bar", "Flow m³/h"],
    cell_size=(640, 300),             # ขนาดต่อช่อง
    time_window=10,                   # keyword อื่นๆ ส่งเข้า PlotConfig ของทุกช่อง
    auto_scale=AutoScaleMode.AUTO,
)
temp.add_series("t").add_zone(80, None, "critical", "trip")
pres.add_series("p").add_threshold(4.6, "max")
dash.show()
```

หรือสร้างเองทีละช่อง (ตั้งค่าแต่ละช่องต่างกันได้):

```python
from live_plot import Dashboard, PlotConfig

dash = Dashboard(2, 1, cell_size=(800, 260), window_name="Plant")
a = dash.add_plot(0, 0, PlotConfig(title="Temp", y_min=0, y_max=120))
b = dash.add_plot(1, 0, PlotConfig(title="Flow", time_window=30))
```

กราฟหลักใหญ่กว่ากราฟอื่นได้ด้วย `rowspan` / `colspan` (แบบ GridSpec ของ matplotlib):

```python
dash = Dashboard(3, 3, cell_size=(560, 290))
main = dash.add_plot(0, 0, PlotConfig(title="Distance"), rowspan=2, colspan=3)   # 2 แถวบนเต็มความกว้าง
temp = dash.add_plot(2, 0, PlotConfig(title="Temp"))                              # แถวล่าง 3 ช่องเล็ก
```

- ทุกช่องเป็น `LivePlot` เต็มตัว ใช้ทุกฟีเจอร์ในคู่มือนี้ได้
- ปุ่มลัดใช้กับทั้งหน้าต่าง: P หยุดทุกช่อง, E export รวมไฟล์เดียว, M ปักหมุดทุกช่อง, Z/X ซูมเฉพาะช่องใต้เมาส์, ลากเมาส์มีผลกับช่องที่เริ่มลาก
- `dash.log_to()` / `dash.export_csv()` ใช้ไฟล์เดียว ชื่อ series เป็น `<title ของช่อง>/<series>`

### 5. ควบคุมแกน Y

```python
from live_plot import AutoScaleMode

PlotConfig(y_min=0, y_max=100)                          # FIXED (ค่าเริ่มต้น)
PlotConfig(auto_scale=AutoScaleMode.AUTO)               # พอดีกับข้อมูลที่เห็น ทั้งขยายและหด
PlotConfig(auto_scale=AutoScaleMode.AUTO_EXPAND)        # ขยายอย่างเดียว ไม่หดกลับ
PlotConfig(y_min=0, y_max=80,
           auto_scale=AutoScaleMode.FIXED_EXPAND)       # ฐาน 0–80 เสมอ ค่าเกินแกนขยายตาม แล้วหดกลับเมื่อค่ากลับเข้าฐาน
```

ปรับ auto-scale ให้เหมาะกับงาน monitor:

```python
PlotConfig(
    auto_scale=AutoScaleMode.AUTO,
    y_min_span=10,          # ไม่ซูมแคบกว่า 10 หน่วย (noise เล็กๆ ไม่ถูกขยายจนดูน่าตกใจ)
    y_floor=0,              # ไม่ต่ำกว่า 0
    y_ceil=150,             # ไม่สูงกว่า 150
    auto_scale_padding=0.1, # เว้นขอบ 10%
    smooth_auto_scale=True, # แกนเลื่อนนุ่มนวล
    auto_scale_speed=0.15,  # 0 = ค้าง, 1 = กระโดดทันที
)
plot.set_y_limits(-50, 50)  # เปลี่ยนช่วง FIXED ระหว่างรัน
plot.toggle_auto_scale()    # = ปุ่ม A: ค้างช่วงที่เห็นตอนนี้ ↔ กลับเป็น auto
```

ตัวเลขบนแกนเป็นเลขกลม (1, 2, 5 × 10ⁿ) ประมาณ `grid_y_divisions` ช่อง

### 6. Zone สีตามสถานะ

<img src="docs/images/monitor.png" alt="กราฟ reactor: zone normal สีเขียว, zone danger สีแดง, เส้น alarm, marker 'valve open' และ 'pump trip', tooltip และขอบแดงตอน alarm" width="100%">

```python
plot.add_zone(None, 60, "good", "normal")       # None = ไม่มีขอบเขต
plot.add_zone(76, 80, "warning", "high")
plot.add_zone(80, None, "critical", "trip")
plot.clear_zones()
```

- ระดับ: `"good"` · `"warning"` · `"serious"` · `"critical"` (หรือกำหนด `color=` เอง)
- เมื่อค่าล่าสุดอยู่ใน zone ที่ไม่ใช่ `good` หัวกราฟจะขึ้นป้าย เช่น `● TRIP` สีตามระดับ
- สถานะแสดงด้วย **จุด + คำ** เสมอ ไม่ใช้สีอย่างเดียว คนตาบอดสีอ่านได้

### 7. Threshold & Alarm

```python
def notify(series, value, threshold):
    print(f"ALARM {series}={value:.1f} > {threshold.value}")

plot.add_threshold(
    80, "alarm",
    above=True,          # False = alarm เมื่อต่ำกว่า
    on_alarm=notify,     # เรียกครั้งเดียวตอนเข้า alarm
    on_clear=lambda s, v, th: print("clear", s),
    hysteresis=2,        # ต้องลงต่ำกว่า 78 ถึงหาย alarm (กันกระพริบ)
    delay=3,             # ต้องเกินค้าง 3 วินาทีถึงแจ้ง (กัน spike)
    color=(61, 60, 220), # BGR, ค่าเริ่มต้นแดง
    show_line=True,      # False = ไม่วาดเส้นประ แต่ยังมี alarm (ขอบแดง, callback, log)
)
plot.alarms              # [(series, Threshold), ...] ที่กำลัง alarm อยู่
plot.clear_thresholds()
```

- ตรวจ **ทุก sample** ตอน `push()` (vectorized) ข้อมูล 10 kHz ก็ไม่พลาด spike
- ระหว่าง alarm ขอบกราฟเปลี่ยนเป็นสีของ threshold
- callback ทำงานบน thread ที่เรียก `push()` ควรทำงานสั้นๆ (เช่นส่งเข้า queue)
- ทุก alarm/clear ถูกบันทึกลง events log ถ้าเปิด `log_to()`

### 8. ตรวจจับสัญญาณหาย (stale)

<img src="docs/images/stale.png" alt="line B หยุดส่งข้อมูล: เส้นจางลงและหัวกราฟขึ้น NO DATA 4s" width="100%">

```python
plot = LivePlot(PlotConfig(stale_after=2))      # ไม่มีข้อมูลใหม่เกิน 2 วินาที = stale
plot.on_stale = lambda name, secs: print(f"{name} เงียบไป {secs:.0f}s")
plot.on_recover = lambda name: print(f"{name} กลับมาแล้ว")
```

- เส้นที่ stale จะจางลง และหัวกราฟขึ้น `○ NO DATA 4s` (สีเทา ไม่ซ้ำกับสีเส้น)
- ระหว่าง Pause ไม่นับเป็น stale
- ใช้คู่กับ `sources.serial()` ได้ดี: ถอดสาย → ขึ้น NO DATA

### 9. Event marker

```python
plot.mark("pump start")             # ที่ sample ล่าสุด
plot.mark("valve open", t=ts)       # ที่เวลาที่ระบุ (โหมดแกนเวลา)
plot.clear_markers()
```

กดปุ่ม **M** เพื่อปักหมุดระหว่างดู (`M1`, `M2`, …) · marker เลื่อนไปกับข้อมูลและหายไปพร้อมข้อมูลเก่า · บันทึกลง events log

### 10. การ์ดสถิติ

<img src="docs/images/stats.png" alt="ข้อมูล 1 kHz แบบแถบ min/max พร้อมการ์ด min avg max sd มุมขวาบน" width="100%">

```python
PlotConfig(show_stats=True)     # หรือกดปุ่ม I
plot.show_stats = True          # เปลี่ยนระหว่างรัน
```

แสดง min / avg / max / sd ของ **ช่วงที่เห็นบนจอ** ของทุกเส้น (ถ้ากำลังดู history ก็คิดเฉพาะช่วงนั้น)

### 11. ย้อนดูข้อมูล (history)

<img src="docs/images/history.png" alt="โหมด history: แกนเวลาเป็น HH:MM:SS, แถบเลือกช่วงสำหรับซูม, status bar ขึ้น HISTORY" width="100%">

| ทำ | ผล |
|---|---|
| ลากเมาส์ซ้าย | เลื่อนย้อนหลัง / ไปข้างหน้า |
| ลากเมาส์ขวา | เลือกช่วง ปล่อยแล้วซูมเข้าช่วงนั้น |
| **Z** / **X** | ซูมเข้า / ออก รอบตำแหน่งเมาส์ |
| **L** หรือดับเบิลคลิก | กลับ live |

```python
plot.pan_x(-1.0)      # ย้อนไป 1 หน้าจอ (บวก = ไปข้างหน้า)
plot.zoom_x(0.5)      # ซูมเข้า 2 เท่า (>1 = ออก), at=0..1 กำหนดจุดศูนย์กลาง
plot.go_live()
```

- ระหว่างดูย้อนหลัง ข้อมูลใหม่ยังเข้า buffer, alarm และ log ทำงานตามปกติ
- โหมดแกนเวลา: ป้ายแกนและ tooltip เปลี่ยนเป็นเวลาจริง `HH:MM:SS` (ทศนิยมตามระดับซูม)
- ย้อนได้ไกลเท่าที่ `buffer_size` เก็บไว้
- status bar ขึ้น `HISTORY` ให้รู้ว่าไม่ได้ดู live อยู่

> **ล้อเมาส์:** backend Qt ของ OpenCV ขยายภาพแบบ pixel เองทุกครั้งที่หมุนล้อ และปิดไม่ได้ จึงไม่ใช้ล้อ ให้ใช้ Z/X หรือลากขวาแทน

### 12. บันทึกลงไฟล์ต่อเนื่อง (logging)

```python
plot.log_to("logs/", rotate=3600)   # ไฟล์ใหม่ทุก 1 ชั่วโมง (None = ไฟล์เดียว)
...
files = plot.stop_logging()          # flush + ปิด, คืนรายชื่อไฟล์
```

ได้ไฟล์ 2 ชุด:

| ไฟล์ | คอลัมน์ | เนื้อหา |
|---|---|---|
| `liveplot_<เวลาเริ่ม>.csv` | `t,series,value` | **ทุก sample** ที่ push เข้ามา (ไม่ใช่แค่ที่อยู่บนจอ) |
| `liveplot_<เวลาเริ่ม>_events.csv` | `t,kind,series,detail` | alarm, clear, stale, recover, marker |

เขียนไฟล์บน background thread ทำให้ `push()` ไม่ต้องรอดิสก์ (วัดได้ > 2 ล้าน sample/วินาที รวมเวลา flush) · `close()` ปิด log ให้อัตโนมัติ

### 13. Export CSV, screenshot, วิดีโอ

```python
path = plot.export_csv()                 # ปุ่ม E · ข้อมูลใน buffer ทั้งหมด → series,t,value
path = plot.export_csv("run1.csv")
img = plot.canvas                        # ภาพปัจจุบัน (H×W×3 BGR numpy)
```

| ปุ่ม | ผล | ไฟล์ |
|---|---|---|
| **S** | screenshot | `liveplot_<เวลา>.png` |
| **V** | เริ่ม/หยุดอัดวิดีโอ (fps ตามที่วัดได้จริง) | `liveplot_<เวลา>.mp4` |
| **E** | export CSV | `liveplot_<เวลา>.csv` |

ไฟล์ทั้งหมดไปที่ `PlotConfig(screenshot_dir=...)` (ค่าเริ่มต้นคือโฟลเดอร์ปัจจุบัน)

### 14. ต่อแหล่งข้อมูล (UDP / Serial / MQTT)

```python
from live_plot import LivePlot, PlotConfig, sources

plot = LivePlot(PlotConfig(time_window=10, stale_after=2))

src = sources.udp(plot, port=9000)                                     # datagram ละบรรทัดหรือหลายบรรทัด
src = sources.serial(plot, "/dev/ttyUSB0", 115200, names=["x", "y"])   # Windows: "COM3"
src = sources.mqtt(plot, "broker.local", "plant/#", username="u", password="p")

plot.show()
src.stop()
print(src.count, src.errors)    # จำนวนค่าที่รับได้ / ข้อความที่อ่านไม่ออก
```

รูปแบบข้อความที่อ่านได้ (หนึ่งข้อความต่อบรรทัด / datagram / MQTT payload):

| ข้อความ | ได้ series |
|---|---|
| `1.2,3.4,5` หรือ `1.2 3.4` หรือ `1;2` | `names` ตามลำดับ ไม่ระบุ → `ch0`, `ch1`, … |
| `temp=21.5 hum=40` หรือ `temp:21.5,hum:40` | `temp`, `hum` |
| `{"temp": 21.5, "on": true}` | `temp` (ใช้เฉพาะค่าตัวเลข) |
| `21.5` (MQTT topic `plant/boiler/temp`) | `temp` (ชื่อชั้นสุดท้ายของ topic) |

- series ใหม่สร้างให้อัตโนมัติเมื่อเห็นครั้งแรก
- อ่านบน background thread ช่องที่อ่านไม่ออกถูกข้ามไป ข้อความที่ไม่ได้ค่าเลยนับใน `errors`
- ถอดสาย serial → ตัวอ่านหยุดเอง ใช้ `stale_after` ช่วยแจ้งบนจอ
- อยาก parse เอง: `sources.parse_line("temp=1 hum=2")` → `{"temp": 1.0, "hum": 2.0}`

ฝั่งอุปกรณ์ เช่น Arduino:

```cpp
Serial.print(analogRead(A0)); Serial.print(','); Serial.println(analogRead(A1));
```

### 15. ดูผ่านเว็บ / มือถือ

```python
plot.serve(8080)                       # http://127.0.0.1:8080
plot.serve(8080, host="0.0.0.0")       # ให้เครื่องอื่นใน LAN ดูได้ (ดูอย่างเดียว)
plot.serve(8080, fps=10, quality=80)   # ปรับ fps / คุณภาพ JPEG
plot.stop_serving()
```

| Endpoint | ให้อะไร |
|---|---|
| `/` | หน้าเว็บเต็มจอ ปรับตามขนาดหน้าจอมือถือ |
| `/stream` | MJPEG (`multipart/x-mixed-replace`) ใช้กับ `<img>` หรือ VLC ได้ |
| `/snapshot.jpg` | ภาพเดียว ณ ตอนนี้ |

**Headless** (server ไม่มีจอ, Raspberry Pi, Docker): ไม่ต้องเปิดหน้าต่าง server วาดภาพเอง

```python
plot = LivePlot(PlotConfig(time_window=30))
plot.add_series("temp")
sources.mqtt(plot, "localhost", "plant/temp")
plot.serve(8080, host="0.0.0.0", block=True)   # Ctrl+C เพื่อหยุด
```

ใช้กับ `Dashboard` ได้ (ส่งทั้งกริด) · stdlib ล้วน ไม่มี dependency เพิ่ม

> ⚠️ ไม่มีระบบรหัสผ่าน ถ้าใช้ `host="0.0.0.0"` ทุกคนในเครือข่ายเดียวกันดูได้ ถ้าจะเปิดออกอินเทอร์เน็ตให้วางหลัง reverse proxy ที่มี auth

### 16. Theme

<img src="docs/images/themes.png" alt="theme dark, light และ midnight เทียบกัน" width="100%">

```python
PlotConfig(theme="dark")     # "dark" (ค่าเริ่มต้น) · "light" · "midnight"
plot.set_theme("light")      # เปลี่ยนระหว่างรัน · ปุ่ม T วนทุก theme
```

สร้าง theme เอง (สีเป็น BGR):

```python
from dataclasses import replace
from live_plot import DARK_THEME, register_theme

register_theme(replace(DARK_THEME, name="ocean", bg=(40, 24, 10), grid_major=(70, 50, 30)))
plot.set_theme("ocean")
```

palette ของ theme ในตัวผ่านการตรวจ: ความต่างของสีสำหรับคนตาบอดสี และความเข้มที่อ่านง่ายบนพื้นของแต่ละ theme

### 17. จอ HiDPI

LivePlot ตรวจ scale ของจอให้อัตโนมัติ (Linux: `Xft.dpi`, Windows: system DPI) แล้ววาดที่ความละเอียดจริง ภาพคมไม่เบลอ ถ้าต้องการกำหนดเอง:

```bash
LIVEPLOT_SCALE=1.5 python app.py          # environment variable
```
```python
PlotConfig(scale=2.0)                     # หรือต่อกราฟ
```

`width`, `height` และ `margin_*` ใน `PlotConfig` เป็นหน่วย logical หน้าต่างจริงจะใหญ่ขึ้นตาม scale

### 18. ใช้ร่วมกับ OpenCV ของคุณเอง

`update()` คืนภาพเป็น numpy array โดยไม่เปิดหน้าต่าง เอาไปซ้อนบนภาพกล้องได้:

```python
plot = LivePlot(PlotConfig(width=400, height=200, title="Confidence",
                           show_shortcuts_hint=False, show_fps=False))
while True:
    ok, frame = cap.read()
    chart = plot.update("conf", detect(frame))
    h, w = chart.shape[:2]
    frame[-h:, -w:] = chart                 # มุมขวาล่าง
    cv2.imshow("Camera", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break
```

---

## ปุ่มลัดและเมาส์

ใช้ได้อัตโนมัติเมื่อใช้ `step()`, `step_all()`, `refresh()` หรือ `show()`

| ปุ่ม | การทำงาน |
|---|---|
| **Q** / **Esc** | ออก |
| **P** / **Space** | หยุด / เล่นต่อ (ระหว่างหยุด ข้อมูลใหม่จะถูกทิ้ง) |
| **S** | Screenshot (PNG) |
| **V** | เริ่ม / หยุดอัดวิดีโอ (MP4) |
| **E** | Export CSV |
| **R** | ล้างข้อมูลทุกเส้น |
| **T** | สลับ theme |
| **A** | auto-scale ↔ ค้างช่วงแกน Y ที่เห็น |
| **M** | ปักหมุด event (M1, M2, …) |
| **I** | แสดง / ซ่อนการ์ดสถิติ |
| **Z** / **X** | ซูมแกน X เข้า / ออก |
| **L** | กลับ live |
| **+** / **−** | target FPS ±10 |

| เมาส์ | การทำงาน |
|---|---|
| เลื่อนในกราฟ | crosshair + tooltip ค่าทุกเส้น ณ ตำแหน่งนั้น |
| ลากซ้าย | เลื่อนดูย้อนหลัง |
| ลากขวา | เลือกช่วงเพื่อซูม |
| ดับเบิลคลิก | กลับ live |

ปิดได้ด้วย `PlotConfig(enable_keyboard=False)` และ `PlotConfig(enable_mouse_tooltip=False)`

---

## API Reference

ทุกอย่าง import จาก `live_plot` ได้โดยตรง

### `LivePlot`

```python
LivePlot(config: PlotConfig | None = None, *, window_name: str = "LivePlot")
```

หน้าต่างจะเปิดเมื่อแสดงครั้งแรกด้วย `step` / `refresh` / `show` · `update()` อย่างเดียวไม่เปิดหน้าต่าง

#### Series

| Method | คืนค่า | รายละเอียด |
|---|---|---|
| `add_series(name, config=None)` | `self` | เพิ่มเส้น `config: SeriesConfig` ไม่ระบุสี = สีถัดไปของ theme |
| `remove_series(name)` | `self` | ลบเส้น |
| `clear(name=None)` | `None` | ล้างข้อมูลเส้นเดียว หรือทุกเส้นถ้าไม่ระบุ (= ปุ่ม R) |

#### รับข้อมูลและวาด

| Method | คืนค่า | รายละเอียด |
|---|---|---|
| `push(value)` / `push(name, value, *, t=None)` | `self` | เก็บข้อมูลโดยไม่วาด · thread-safe · `value` เป็นค่าเดี่ยว, list หรือ numpy array · `t` เป็นวินาที (ค่าเดี่ยวหรือ array ยาวเท่า value) ไม่ระบุ = `time.time()` · แบบไม่มีชื่อใช้ series เริ่มต้น `"_default"` |
| `push_all(data: dict)` | `self` | `push` หลายเส้นพร้อมกัน `{"a": 1.0, "b": array}` |
| `refresh()` | `bool` | วาด + แสดง + รับปุ่ม ถ้าถึงเวลาเฟรม ไม่งั้นคืนทันที · ไม่เคย sleep · `True` = ผู้ใช้ขอออก |
| `show()` | `None` | วาดและแสดงไปเรื่อยๆ จนผู้ใช้ออก (block แบบ `plt.show()`) |
| `step(value)` / `step(name, value, color=None)` | `bool` | ใส่ข้อมูล + วาด + แสดง + รับปุ่ม + คุม FPS · `True` = ออก |
| `step_all(data: dict)` | `bool` | `step` หลายเส้น · `step_all({})` วาดอย่างเดียว |
| `update(value)` / `update(name, value, color=None)` | `np.ndarray` | ใส่ข้อมูล + วาดลงภาพ ไม่แสดงหน้าต่าง |
| `update_all(data: dict)` | `np.ndarray` | `update` หลายเส้น วาดครั้งเดียว |

ออกด้วยปุ่ม Q / Esc หรือปิดหน้าต่าง → LivePlot เรียก `close()` ให้เอง

#### Monitoring

| Method / attribute | คืนค่า | รายละเอียด |
|---|---|---|
| `add_zone(lo, hi, level="warning", label="", *, color=None)` | `self` | แถบสีช่วงค่า `None` = ไม่มีขอบ · `level` เป็น good / warning / serious / critical (อื่นๆ → `ValueError`) |
| `clear_zones()` | `None` | ลบทุก zone |
| `add_threshold(value, label="", *, color=None, above=True, on_alarm=None, hysteresis=0.0, delay=0.0, on_clear=None, show_line=True)` | `self` | เส้นจำกัด + alarm · callback `(series, value, threshold)` · `show_line=False` = alarm อย่างเดียว ไม่วาดเส้น |
| `clear_thresholds()` | `None` | ลบทุก threshold และ alarm |
| `alarms` | `list[(str, Threshold)]` | เส้นที่กำลัง alarm อยู่ |
| `on_stale` | attribute | `callback(series, seconds)` เมื่อเส้นเงียบเกิน `stale_after` |
| `on_recover` | attribute | `callback(series)` เมื่อข้อมูลกลับมา |
| `mark(label="", t=None)` | `self` | ปักหมุด event ที่ sample ล่าสุด หรือเวลา `t` |
| `clear_markers()` | `None` | ลบทุก marker |
| `show_stats` | `bool` (ตั้งค่าได้) | การ์ดสถิติ (= ปุ่ม I) |

#### History และแกน

| Method | คืนค่า | รายละเอียด |
|---|---|---|
| `zoom_x(factor, at=None)` | `self` | ซูมแกน X `factor < 1` = เข้า · `at` = ตำแหน่ง 0..1 ที่เป็นจุดศูนย์กลาง (ค่าเริ่มต้นตรงกลาง) |
| `pan_x(fraction)` | `self` | เลื่อนเป็นสัดส่วนของความกว้าง ลบ = ย้อนหลัง |
| `go_live()` | `self` | ออกจาก history |
| `set_y_limits(y_min, y_max)` | `None` | เปลี่ยนช่วงแกน Y แบบ fixed |
| `toggle_auto_scale()` | `AutoScaleMode` | ค้างช่วงที่เห็น ↔ กลับเป็นโหมด auto เดิม (= ปุ่ม A) |

#### บันทึก, ส่งออก, เว็บ

| Method | คืนค่า | รายละเอียด |
|---|---|---|
| `log_to(directory, rotate=3600)` | `self` | บันทึกทุก sample + event ลง CSV ต่อเนื่อง · `rotate` วินาที หรือ `None` |
| `stop_logging()` | `list[str]` | ปิด log คืน path ของไฟล์ทั้งหมด |
| `export_csv(path=None)` | `str` | buffer ทั้งหมด → CSV `series,t,value` |
| `serve(port=8080, host="127.0.0.1", *, fps=10.0, quality=80, block=False)` | `WebServer` | MJPEG server · `.url`, `.frames_sent`, `.stop()` · `port=0` = สุ่ม port ว่าง |
| `stop_serving()` | `None` | ปิด web server |

#### หน้าต่างและสถานะ

| Method / property | คืนค่า | รายละเอียด |
|---|---|---|
| `set_theme(name)` | `None` | เปลี่ยน theme เส้นที่ใช้สีอัตโนมัติจะเปลี่ยนสีตาม |
| `paused` | `bool` (ตั้งค่าได้) | หยุดรับข้อมูล (= ปุ่ม P) |
| `fps` | `float` | FPS ที่วัดได้จริง |
| `canvas` | `np.ndarray` | ภาพล่าสุด H×W×3 BGR |
| `close()` | `None` | ปิดหน้าต่างของตัวเอง, video, log, web server · เรียกซ้ำได้ |
| `LivePlot.from_legacy(w, h, yLimit, interval, invert, char)` | `LivePlot` | สร้างแบบ constructor ของ v1 |

### `Dashboard` และ `subplots`

```python
Dashboard(rows, cols, *, cell_size=(640, 280), window_name="LivePlot Dashboard",
          target_fps=60, theme="dark", screenshot_dir=".")

subplots(rows=1, cols=1, *, titles=None, cell_size=(640, 280), window_name="LivePlot Dashboard",
         target_fps=60, theme="dark", **plot_kwargs) -> tuple[Dashboard, list[LivePlot]]
```

| Method / property | รายละเอียด |
|---|---|
| `add_plot(row, col, config=None, *, rowspan=1, colspan=1)` | สร้าง `LivePlot` ที่ช่อง (row, col) กินพื้นที่ `rowspan` × `colspan` ช่อง ขนาดมาจาก `cell_size` |
| `plots` | รายการกราฟทุกช่อง เรียงตามแถว |
| `refresh()` · `show()` · `step_all({})` | วาด / แสดงทั้งกริด (เหมือน `LivePlot`) |
| `paused` · `show_stats` · `set_theme()` · `toggle_auto_scale()` · `clear()` | มีผลกับทุกช่อง |
| `mark(label, t)` · `go_live()` | ทุกช่อง |
| `zoom_x(factor, at)` | ช่องใต้เมาส์ (หรือทุกช่องถ้าเมาส์ไม่อยู่ในหน้าต่าง) |
| `log_to()` · `stop_logging()` · `export_csv()` | ไฟล์เดียวรวมทุกช่อง series = `<title>/<series>` |
| `serve()` | สตรีมทั้งกริด |
| `close()` | ปิดทุกอย่าง |

`subplots()` ส่ง `**plot_kwargs` (เช่น `time_window`, `auto_scale`, `y_min`, `buffer_size`, `stale_after`) เข้า `PlotConfig` ของทุกช่อง และใช้ `titles[i]` เป็นชื่อแต่ละช่อง

### `PlotConfig`

| Field | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| **ขนาด** | | |
| `width`, `height` | `800`, `480` | ขนาดภาพ (logical px) |
| `margin_left`, `margin_top`, `margin_right`, `margin_bottom` | `64`, `50`, `20`, `40` | ระยะขอบรอบพื้นที่กราฟ |
| `scale` | `None` | HiDPI scale · `None` = `LIVEPLOT_SCALE` หรือตรวจอัตโนมัติ |
| **แกน Y** | | |
| `y_min`, `y_max` | `0.0`, `100.0` | ช่วงแกนในโหมด FIXED (และค่าเริ่มต้นของ auto) |
| `auto_scale` | `AutoScaleMode.FIXED` | `FIXED` · `AUTO` · `AUTO_EXPAND` · `FIXED_EXPAND` |
| `auto_scale_padding` | `0.1` | เว้นขอบบน/ล่าง (สัดส่วนของช่วง) |
| `y_min_span` | `0.0` | auto-scale ไม่แคบกว่านี้ |
| `y_floor`, `y_ceil` | `None` | auto-scale ไม่ต่ำ / สูงกว่านี้ |
| `smooth_auto_scale` | `True` | แกนเลื่อนแบบนุ่มนวล |
| `auto_scale_speed` | `0.15` | ความเร็วการเลื่อน (0..1) |
| `invert_y` | `True` | `True` = ค่ามากอยู่บน (ปกติ) |
| `grid_y_divisions` | `5` | จำนวนช่องตารางแกน Y โดยประมาณ (ปัดเป็นเลขกลม) |
| **ข้อมูล** | | |
| `buffer_size` | `None` | จำนวน sample ต่อเส้น · `None` = 200 หรือ 100,000 ถ้าตั้ง `time_window` |
| `time_window` | `None` | วินาทีที่แสดง · ตั้งแล้วแกน X เป็นเวลา |
| `stale_after` | `None` | วินาทีไม่มีข้อมูลก่อนขึ้น NO DATA · `None` = ปิด |
| **การแสดงผล** | | |
| `title` | `""` | ชื่อกราฟ (มุมซ้ายบน) |
| `readout` | `None` | ชื่อ series ที่แสดงค่าล่าสุดเป็นตัวเลขใหญ่มุมขวาบน · ขนาดตาม `margin_top` (เช่น `margin_top=90` ตัวใหญ่ขึ้น) |
| `readout_unit` | `""` | หน่วยต่อท้ายตัวเลขใหญ่ เช่น `"cm"` |
| `theme` | `"dark"` | `"dark"` · `"light"` · `"midnight"` · ชื่อที่ register เอง |
| `show_legend` | `True` | หัวกราฟ: ชื่อ + ค่าล่าสุดของแต่ละเส้น |
| `show_stats` | `False` | การ์ดสถิติ |
| `show_fps` | `True` | FPS มุมขวาล่าง |
| `show_zero_line` | `True` | เส้นที่ 0 เมื่ออยู่ในช่วง |
| `show_shortcuts_hint` | `True` | แถบปุ่มลัดด้านล่าง |
| `antialiased` | `True` | เส้นแบบ anti-aliased |
| **การโต้ตอบ** | | |
| `enable_keyboard` | `True` | ปุ่มลัด |
| `enable_mouse_tooltip` | `True` | crosshair + tooltip |
| `screenshot_dir` | `"."` | โฟลเดอร์สำหรับ PNG / MP4 / CSV |
| `target_fps` | `60` | FPS เป้าหมาย · `0` = ไม่จำกัด |
| **เลิกใช้แล้ว** | | |
| `min_update_interval` | `0` | ไม่มีผลแล้ว ใช้ `push()` + `refresh()` แทน |
| `grid_x_spacing` | `50` | ไม่มีผลแล้ว (เก็บไว้ให้โค้ดเก่ารันได้) |

property ที่คำนวณให้: `plot_x`, `plot_y`, `plot_w`, `plot_h` (กรอบพื้นที่กราฟ)

### `SeriesConfig`

| Field | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `label` | `""` | ชื่อที่แสดง (ว่าง = ใช้ชื่อ series) |
| `color` | `None` | BGR · `None` = palette ของ theme |
| `line_width` | `1` | ความหนาเส้น (logical px) |
| `show_dot` | `True` | จุดที่ค่าล่าสุด |
| `dot_radius` | `3` | ขนาดจุด |
| `show_value` | `True` | แสดงค่าล่าสุดที่หัวกราฟ |
| `show_glow` | `False` | วงเรืองแสงรอบจุดล่าสุด |

### `Threshold` และ `Zone`

```python
Threshold(value, label="", color=(61, 60, 220), above=True,
          on_alarm=None, hysteresis=0.0, delay=0.0, on_clear=None, show_line=True)
Zone(lo, hi, level="warning", label="", color=None)
```

ปกติไม่ต้องสร้างเอง ใช้ `add_threshold()` / `add_zone()` · `hysteresis` และ `delay` ต้องไม่ติดลบ · `Zone` สลับ `lo`/`hi` ให้ถ้าใส่กลับด้าน

### `AutoScaleMode`

| ค่า | พฤติกรรม |
|---|---|
| `FIXED` | ใช้ `y_min` / `y_max` ตลอด |
| `AUTO` | พอดีกับข้อมูลที่เห็น ขยายและหด |
| `AUTO_EXPAND` | ขยายอย่างเดียว เหมาะกับกราฟที่อยากให้แกนนิ่ง |
| `FIXED_EXPAND` | แสดง `y_min`–`y_max` เสมอ ข้อมูลเกินช่วงแกนขยายตาม และกลับเป็นช่วงฐานเมื่อค่าเกินเลื่อนพ้นจอ เหมาะกับ sensor ที่มีช่วงใช้งานปกติ |

### `sources`

| Function | รายละเอียด |
|---|---|
| `udp(plot, port, host="0.0.0.0", names=None)` | ฟัง UDP · หนึ่งบรรทัดใน datagram = หนึ่งข้อความ |
| `serial(plot, port, baudrate=115200, names=None, **serial_kwargs)` | อ่านทีละบรรทัดจาก serial (ต้องมี `pyserial`) · `serial_kwargs` ส่งต่อให้ `serial.Serial` |
| `mqtt(plot, broker, topic, port=1883, names=None, username=None, password=None)` | subscribe topic (ใช้ wildcard ได้) (ต้องมี `paho-mqtt` 1.x หรือ 2.x) |
| `parse_line(text, names=None)` | แปลงข้อความเป็น `{series: float}` |

ทุกตัวคืน `Source` ที่มี `.stop(timeout=2.0)`, `.running`, `.count`, `.errors`

### Theme

| ชื่อ | รายละเอียด |
|---|---|
| `Theme` | dataclass: `name`, `bg`, `grid_major`, `grid_minor`, `grid_center`, `border`, `axis_label`, `title`, `value_text`, `fps_text`, `legend_bg`, `legend_alpha`, `series_colors` (สี BGR ทั้งหมด) |
| `DARK_THEME`, `LIGHT_THEME`, `MIDNIGHT_THEME` | theme ในตัว |
| `get_theme(name)` | ดึง theme ตามชื่อ (`KeyError` ถ้าไม่มี) |
| `register_theme(theme)` | เพิ่ม theme ใช้ได้ทั้ง `PlotConfig(theme=...)`, `set_theme()` และปุ่ม T |

### เครื่องมือระดับล่าง

ใช้เมื่อสร้าง loop หรือ UI เอง

| ชื่อ | รายละเอียด |
|---|---|
| `export_csv(series_map, order, path=None, directory=".", labels=None)` | เขียน CSV จาก dict ของ series |
| `save_screenshot(canvas, directory=".")` | บันทึก PNG คืน path |
| `VideoRecorder(width, height, fps=30.0, directory=".")` | `.start(fps=None)`, `.write_frame(img)`, `.stop()`, `.is_recording`, `.filepath` |
| `MouseTracker` | ติดตามเมาส์บนหน้าต่าง OpenCV: `.attach(window_name)`, `.position`, `.drain()` |
| `process_key(key)` | แปลง key code → `KeyAction` |
| `FrameTimer`, `TimingStrategy` | คุม FPS ข้ามแพลตฟอร์ม: `ADAPTIVE` (ค่าเริ่มต้น), `HYBRID` (แม่นที่สุด), `UNLIMITED` |
| `PlatformInfo`, `apply_platform_fixes()`, `cleanup_platform()` | ตรวจ OS, เพิ่มความละเอียด timer บน Windows, HiDPI · LivePlot เรียกให้เองอยู่แล้ว |

### Environment variables

| ตัวแปร | ผล |
|---|---|
| `LIVEPLOT_SCALE` | บังคับ HiDPI scale เช่น `1.5` |
| `QT_QPA_PLATFORM` | บน Wayland LivePlot ตั้งเป็น `xcb` ให้ ถ้าคุณตั้งไว้เองจะใช้ค่าของคุณ |
| `QT_FONT_DPI` | LivePlot ตั้งเป็น `96` เพื่อไม่ให้ Qt ขยายภาพซ้ำ ถ้าคุณตั้งไว้เองจะใช้ค่าของคุณ |

---

## ประสิทธิภาพ

วัดบน Linux, Python 3.13 (`LIVEPLOT_SCALE=1`, 800×480):

| งาน | ผล |
|---|---|
| วาด 8 เส้น × 2,000 จุด | ~9 ms/เฟรม |
| วาด 8 เส้น × 20,000 จุด | ~8 ms/เฟรม |
| วาด 8 เส้น × 200,000 จุด | ~13 ms/เฟรม (แกนเวลา ~16 ms) |
| `push()` ทีละ batch 1,000 ค่า | ~386 ล้าน sample/วินาที |
| `push()` ทีละค่า | ~1 ล้าน sample/วินาที |
| `push()` + `log_to()` (รวม flush ลงดิสก์) | ~2.2 ล้าน sample/วินาที |
| UDP / MQTT (ทดสอบกับโปรเซสอุปกรณ์แยก) | ไม่หาย: 1166/1166 และ 894/894 ค่า |
| เว็บ MJPEG (ขอ 15 fps) | client ได้ ~14 fps ทั้งแบบมีหน้าต่างและ headless |

เคล็ดลับ:

- ข้อมูลเกินความกว้างจอจะถูกย่อเป็น min/max/mean ต่อคอลัมน์ pixel อัตโนมัติ ไม่ต้องลดข้อมูลเอง
- ส่งเป็น numpy batch เร็วกว่าส่งทีละค่าหลายร้อยเท่า
- ภาพพื้นหลัง (grid, แกน, zone) ถูก cache ไว้ วาดใหม่เฉพาะเมื่อแกนเปลี่ยน

---

## ตัวอย่างงานจริง

<details>
<summary><b>Arduino / ESP32 ผ่าน Serial</b></summary>

```python
from live_plot import LivePlot, PlotConfig, sources

plot = LivePlot(PlotConfig(title="Arduino", time_window=10, y_min=0, y_max=1023, stale_after=1))
src = sources.serial(plot, "/dev/ttyUSB0", 115200, names=["A0", "A1"])   # Windows: "COM3"
plot.log_to("logs/")
plot.show()
src.stop()
```
</details>

<details>
<summary><b>เครื่องจักรหลายตัวผ่าน MQTT + แจ้งเตือน</b></summary>

```python
from live_plot import AutoScaleMode, sources, subplots

dash, (boiler, pump) = subplots(1, 2, titles=["Boiler", "Pump"], time_window=60,
                                auto_scale=AutoScaleMode.AUTO, stale_after=5)
boiler.add_zone(90, None, "critical", "hot")
boiler.add_threshold(95, "trip", delay=2, hysteresis=3,
                     on_alarm=lambda s, v, th: print(f"TRIP {s}={v:.1f}"))
sources.mqtt(boiler, "broker.local", "plant/boiler/#")
sources.mqtt(pump, "broker.local", "plant/pump")      # payload JSON {"rpm": .., "amps": ..}
dash.log_to("logs/", rotate=3600)
dash.serve(8080, host="0.0.0.0")                       # ดูจากมือถือได้ด้วย
dash.show()
```
</details>

<details>
<summary><b>Network traffic (หลาย thread)</b></summary>

```python
import threading, time, psutil
from live_plot import LivePlot, PlotConfig, AutoScaleMode, SeriesConfig

plot = LivePlot(PlotConfig(title="Network KB/s", time_window=60, auto_scale=AutoScaleMode.AUTO, y_floor=0))
plot.add_series("rx", SeriesConfig(label="RX")).add_series("tx", SeriesConfig(label="TX"))

def monitor():
    prev = psutil.net_io_counters()
    while True:
        time.sleep(0.1)
        cur = psutil.net_io_counters()
        plot.push_all({"rx": (cur.bytes_recv - prev.bytes_recv) / 102.4,
                       "tx": (cur.bytes_sent - prev.bytes_sent) / 102.4})
        prev = cur

threading.Thread(target=monitor, daemon=True).start()
plot.show()
```
</details>

<details>
<summary><b>ML training loss</b></summary>

```python
from live_plot import LivePlot, PlotConfig, AutoScaleMode, SeriesConfig

plot = LivePlot(PlotConfig(title="Training", auto_scale=AutoScaleMode.AUTO, buffer_size=10_000,
                           y_floor=0, show_fps=False))
plot.add_series("train", SeriesConfig(label="train loss"))
plot.add_series("val", SeriesConfig(label="val loss"))

for step, batch in enumerate(loader):
    plot.push("train", train_step(batch))
    if step % 100 == 0:
        plot.push("val", evaluate())
    if step % 5000 == 0:
        plot.mark(f"step {step}")
    if plot.refresh():
        break
```
</details>

<details>
<summary><b>Headless บน Raspberry Pi (ดูผ่านเว็บอย่างเดียว)</b></summary>

```python
import threading, time
from live_plot import LivePlot, PlotConfig

plot = LivePlot(PlotConfig(title="CPU °C", time_window=120, stale_after=5))
plot.add_series("cpu")

def read_temp():
    while True:
        plot.push("cpu", int(open("/sys/class/thermal/thermal_zone0/temp").read()) / 1000)
        time.sleep(1)

threading.Thread(target=read_temp, daemon=True).start()
plot.serve(8080, host="0.0.0.0", block=True)   # เปิด http://<ip ของ pi>:8080
```
</details>

---

## แก้ปัญหา & FAQ

<details>
<summary><b>หน้าต่างไม่ขึ้น / ค้าง</b></summary>

ถ้าใช้ `update()` แล้ว `cv2.imshow()` เอง ต้องมี `cv2.waitKey(1)` ใน loop ด้วย · ถ้าใช้ `step()` / `refresh()` / `show()` LivePlot จัดการให้แล้ว
</details>

<details>
<summary><b>เรียกจาก thread อื่นแล้วพัง</b></summary>

GUI ของ OpenCV ต้องอยู่ใน main thread: `push()` / `update()` เรียกจาก thread ไหนก็ได้ แต่ `step()`, `refresh()` และ `show()` ต้องเรียกจาก main thread
</details>

<details>
<summary><b>KeyError: Series 'xxx' not found</b></summary>

ต้อง `add_series("xxx")` ก่อน `push("xxx", ...)` · ยกเว้นแบบไม่มีชื่อ `plot.push(25.0)` ที่สร้าง series ให้เอง และ `sources.*` ที่สร้างให้อัตโนมัติ
</details>

<details>
<summary><b>ภาพเบลอ / ตัวหนังสือเล็กหรือใหญ่เกินบนจอ HiDPI</b></summary>

ตั้ง `LIVEPLOT_SCALE=1.5` (หรือค่าของจอคุณ) หรือ `PlotConfig(scale=...)` ดู [HiDPI](#17-จอ-hidpi)
</details>

<details>
<summary><b>Linux: "Could not find the Qt platform plugin 'wayland'"</b></summary>

LivePlot ตั้ง `QT_QPA_PLATFORM=xcb` ให้อัตโนมัติก่อน import `cv2` (ใช้ X11 ผ่าน XWayland) · ถ้าโค้ดคุณ import `cv2` ก่อน `live_plot` ให้สลับลำดับ หรือ `export QT_QPA_PLATFORM=xcb`
</details>

<details>
<summary><b>หมุนล้อเมาส์แล้วภาพขยายแตก</b></summary>

backend Qt ของ OpenCV ขยายภาพเองทุกครั้งที่หมุนล้อ ปิดไม่ได้ · ใช้ Z/X หรือลากขวาเพื่อซูมแทน · ดับเบิลคลิกเพื่อกลับ live
</details>

<details>
<summary><b>อัดวิดีโอไม่ได้ (Linux)</b></summary>

ติดตั้ง codec: `sudo apt install ffmpeg`
</details>

<details>
<summary><b>ไฟล์ screenshot / CSV ไปอยู่ไหน</b></summary>

โฟลเดอร์ปัจจุบัน เปลี่ยนด้วย `PlotConfig(screenshot_dir="captures/")` · log อยู่ในโฟลเดอร์ที่ส่งให้ `log_to()`
</details>

<details>
<summary><b>ย้ายจากโค้ด v1 / v2</b></summary>

```python
plot = LivePlot.from_legacy(w=640, h=480, yLimit=[0, 100], char="Y")   # constructor แบบ v1
```
`update()` และ `step()` ยังใช้ได้เหมือนเดิม สำหรับข้อมูลเร็วแนะนำให้เปลี่ยนเป็น `push()` + `show()`
</details>

---

## พัฒนาต่อ

```bash
git clone https://github.com/KittipoomNaknut/Real-Time-Monitoring.git
cd Real-Time-Monitoring
uv sync                                           # ติดตั้ง + dev tools (pytest, ruff, pyserial, paho-mqtt)
uv run pytest -q                                  # unit tests
uv run ruff check . && uv run ruff format .       # lint + format
uv run --with pillow python docs/make_images.py   # สร้างภาพใน README ใหม่
```

```
src/live_plot/
├── core.py            LivePlot: API, ingest, alarm, stale, history, log, เว็บ
├── dashboard.py       Dashboard + subplots()
├── renderer.py        วาดทั้งหมด: background cache, decimation, header, tooltip, การ์ด
├── series.py          ring buffer (ค่า + เวลา) แบบ vectorized
├── config.py          PlotConfig, SeriesConfig, Threshold, Zone, AutoScaleMode
├── colors.py          Theme + palette
├── sources.py         UDP / Serial / MQTT + parse_line
├── web.py             MJPEG server (stdlib)
├── logger.py          CsvLogger (background thread + rotate)
├── interactions.py    เมาส์, ปุ่มลัด, screenshot, video, export_csv
├── frame_timer.py     คุม FPS ข้ามแพลตฟอร์ม
├── platform_utils.py  Windows timer, HiDPI, Wayland
└── demo.py            python -m live_plot.demo <name>
```

รายละเอียดการทำงานภายในอยู่ที่ [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · ประวัติการเปลี่ยนแปลงที่ [CHANGELOG.md](CHANGELOG.md)

**ขั้นตอนทำงาน:** หนึ่งฟีเจอร์ต่อหนึ่ง branch (`feat/…`, `fix/…`, `docs/…`) → PR → CI ผ่าน (ruff + pytest บน Ubuntu/Windows × Python 3.10/3.13) → rebase merge · commit message แบบ [Conventional Commits](https://www.conventionalcommits.org/)

---

## ผู้พัฒนาและการติดต่อ

**Kittipoom Naknut** — ผู้สร้างและผู้ดูแลโครงการ

| ช่องทาง | ใช้สำหรับ |
|---|---|
| [GitHub Issues](https://github.com/KittipoomNaknut/Real-Time-Monitoring/issues) | แจ้งข้อผิดพลาด, เสนอฟีเจอร์, สอบถามการใช้งาน |
| [Pull Requests](https://github.com/KittipoomNaknut/Real-Time-Monitoring/pulls) | ส่งการแก้ไขหรือฟีเจอร์ใหม่ |
| อีเมล [kittipoomnak02@gmail.com](mailto:kittipoomnak02@gmail.com) | ติดต่อเรื่องอื่นๆ และแจ้งปัญหาด้านความปลอดภัยแบบส่วนตัว |
| GitHub [@KittipoomNaknut](https://github.com/KittipoomNaknut) | ผลงานอื่นของผู้พัฒนา |

## สัญญาอนุญาต

เผยแพร่ภายใต้ [MIT License](LICENSE) · ใช้ แก้ไข และนำไปใช้เชิงพาณิชย์ได้ โดยคงข้อความลิขสิทธิ์และสัญญาอนุญาตไว้

---

<div align="center">

© 2026 Kittipoom Naknut · [MIT License](LICENSE)

</div>
