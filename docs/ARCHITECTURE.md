# LivePlot: การทำงานภายใน

เอกสารนี้สำหรับคนที่จะแก้หรือขยาย LivePlot ส่วนวิธีใช้งานอยู่ใน [README](../README.md)

## ภาพรวม

```mermaid
flowchart TB
    subgraph ingest["รับข้อมูล (thread ไหนก็ได้)"]
        push["LivePlot.push / push_all"] --> ing["_ingest() under RLock"]
        src["sources.* (background thread)"] --> push
        ing --> ser["Series.extend()<br/>ring buffer ค่า + เวลา"]
        ing --> alarm["_check_alarms()<br/>hysteresis / delay state machine"]
        ing --> log["_log_samples() → CsvLogger queue"]
    end
    subgraph frame["ทุกเฟรม (main thread)"]
        refresh["refresh / show / step"] --> render["_do_render()"]
        render --> stale["_check_stale()"]
        render --> R["Renderer.render()"]
        R --> disp["_display_and_handle()<br/>imshow · waitKey · mouse · keys"]
        disp --> web["WebServer.publish()"]
    end
    ser -. อ่านตอนวาด .-> R
```

ทุกอย่างใน `LivePlot` ป้องกันด้วย `threading.RLock` ตัวเดียว: `push()` ถือ lock แค่ช่วงเขียน buffer (vectorized, ไมโครวินาที) และการวาดถือ lock ตลอดเฟรม เพื่อไม่ให้ภาพฉีก

## Modules

| Module | หน้าที่ |
|---|---|
| `core.py` | `LivePlot`: public API, `_ingest`, alarm, stale, history (zoom/pan), log, web, ปุ่มและเมาส์ |
| `dashboard.py` | `Dashboard(LivePlot)`: กริดของ `LivePlot` ลูก วาดลง canvas เดียว, ส่ง event เมาส์ไปช่องที่ถูกต้อง |
| `renderer.py` | วาดทุกอย่างลง numpy canvas ไม่รู้จักหน้าต่าง |
| `series.py` | `Series`: ring buffer ของค่า (และเวลา ถ้าเปิด `track_time`) |
| `config.py` | dataclass ของการตั้งค่า, `STATUS_COLORS`, `STATUS_RANK` |
| `colors.py` | `Theme`, theme ในตัว, registry |
| `sources.py` | `parse_line`, `Source`, `udp`/`serial`/`mqtt` |
| `web.py` | `WebServer`: MJPEG บน `ThreadingHTTPServer` |
| `logger.py` | `CsvLogger`: เขียน CSV บน background thread ผ่าน `SimpleQueue` |
| `interactions.py` | `MouseTracker`, `KeyAction`/`process_key`, screenshot, `VideoRecorder`, `export_csv` |
| `frame_timer.py` | `FrameTimer`: คุมจังหวะเฟรมและ `waitKey` |
| `platform_utils.py` | ตั้ง env ของ Qt ก่อน import `cv2`, HiDPI, timer resolution บน Windows, normalize key |

## Series: ring buffer

- เก็บใน `np.ndarray` ขนาด `buffer_size` คงที่ เขียนวนด้วย `_ring_write()` (สูงสุด 2 slice copy ต่อ batch)
- `extend(values, t)` ทำความสะอาดทั้ง batch แบบ vectorized (`None`, สตริง, `inf` → `NaN`) แล้วคืน batch ที่ทำความสะอาดแล้ว ให้ alarm และ logger ใช้ต่อ (batch ที่ใหญ่กว่า buffer ก็ยังถูกตรวจและ log ครบ)
- `total` นับ sample ทั้งหมดที่เคยรับ ใช้วาง marker และ history ในโหมด index
- `get_data()` / `get_times()` คืนข้อมูลเรียงจากเก่าไปใหม่
- ใช้ `__slots__` ลดหน่วยความจำและเวลาเข้าถึง attribute

## Renderer: หนึ่งเฟรม

`Renderer.render()` ทำตามลำดับ:

| ขั้น | งาน |
|---|---|
| 0 | `_visible()`: หาข้อมูลที่อยู่บนจอ เป็น `(fx, data)` ต่อ series (`fx` = ตำแหน่ง x เป็นสัดส่วน 0..1) |
| 1 | `_compute_auto_scale()` จากข้อมูลที่เห็นเท่านั้น, จำกัดด้วย `y_min_span` / `y_floor` / `y_ceil` |
| 2 | `_lerp_y_axis()`: เลื่อนแกนแบบนุ่มนวล |
| 3 | `_rebuild_background()` เฉพาะเมื่อ dirty: zone, grid, ป้ายแกน (เลขกลมจาก `_y_ticks`), เส้น 0, threshold, title |
| 4 | copy background ลง canvas |
| 5 | `_draw_series()`: ถ้าจุดมากกว่าคอลัมน์ pixel ใช้ `_decimate_band()` แล้ววาดแถบ min/max โปร่งใส + เส้น mean |
| 5a–c | กรอบเลือกช่วง (ลากขวา), marker, การ์ดสถิติ |
| 6 | `_draw_header()`: สี + ชื่อ + ค่าล่าสุด + ป้าย zone หรือ `NO DATA` |
| 8 | tooltip ที่ตำแหน่งเมาส์, กรอบสีตอน alarm |
| 9 | FPS + status bar |

ผลของขั้น 0 (`views`) ใช้ร่วมกันทั้ง auto-scale, การวาด, การ์ดสถิติ และ tooltip จึงคิดครั้งเดียวต่อเฟรม และทุกส่วนเห็นข้อมูลชุดเดียวกัน

### Decimation

`_decimate_band(fx, data, columns)` หา index เริ่มของแต่ละคอลัมน์ pixel ด้วย `np.searchsorted` แล้วใช้ `np.fmin.reduceat` / `np.fmax.reduceat` / `np.add.reduceat` ได้ min, max, mean ต่อคอลัมน์ในรอบเดียว O(n) ทำให้ 200,000 จุดเหลือไม่เกินความกว้างจอ โดย spike ไม่หาย (อยู่ในแถบ min/max) และ `NaN` ยังเป็นช่องว่าง

### แกน X และ history

- **index mode**: live = กระจาย buffer เต็มความกว้าง · history = เลข sample จัดให้ตรงกันที่ sample ล่าสุด `x = total - count + arange(count)`
- **time mode**: live = `[t_end - time_window, t_end]` โดย `t_end` คือเวลาล่าสุดของทุก series · history = ช่วงใน `Renderer.view`
- `Renderer.view` เป็น `None` ตอน live การตั้งค่า view จะ mark background dirty (ป้ายแกนเปลี่ยน)
- `LivePlot._set_view()` จำกัด view ให้อยู่ในข้อมูลที่ buffer มี และไม่แคบเกินไป (0.05 วินาที หรือ 4 sample)

### HiDPI

`prepare_qt_environment()` (เรียกใน `__init__.py` ก่อน import `cv2`) ตั้ง `QT_QPA_PLATFORM=xcb` บน Wayland และ `QT_FONT_DPI=96` ให้ Qt ไม่ขยายภาพเอง แล้วบันทึก scale จริงของจอจาก `Xft.dpi` · Renderer วาดที่ `scale` นั้น: `_u()` แปลงหน่วย logical เป็น pixel, `_thin()` ปัดความหนาเส้นให้คม · `_geom` เก็บกรอบกราฟเป็น pixel จริง

## Alarm

`_check_alarms(name, values, t)` ทำงานกับทั้ง batch แบบ vectorized ต่อ threshold:

1. แต่ละ sample เป็น "เข้า" (เลยเส้น) หรือ "ออก" (กลับมาเลยเส้น `value ∓ hysteresis`) หรือไม่ใช่ทั้งคู่ (อยู่ในแถบ hysteresis หรือ `NaN`)
2. สถานะ breach หลังแต่ละ sample = event ล่าสุด หาด้วย `np.maximum.accumulate` ไม่มี loop ต่อ sample
3. เวลาเริ่มของช่วง breach หาแบบเดียวกัน แล้ว `active = breach & (t - start ≥ delay)`
4. loop เฉพาะจุดที่ `active` เปลี่ยน: ขอบขึ้นเรียก `on_alarm`, ขอบลงเรียก `on_clear` และบันทึกลง events log

สถานะเก็บใน `_alarm_state[(series, index)] = (breach, start_t, active)` จึงต่อเนื่องข้าม batch

## Stale

`_check_stale()` ถูกเรียกทุกเฟรม เทียบ `time.monotonic()` กับเวลารับข้อมูลล่าสุดต่อ series (`_last_data`) · ขอบเปลี่ยนสถานะเรียก `on_stale` / `on_recover` และบันทึก event · ข้ามระหว่าง pause

## Logging

`CsvLogger` รับ `(t, series, values)` ผ่าน `SimpleQueue` ตัว thread เขียนแต่ละ batch เป็นข้อความก้อนเดียว (`"".join`) · rotate เมื่อไฟล์ปัจจุบันเปิดมานานครบ `rotate` วินาที · `close()` ใส่ sentinel แล้ว join thread ให้ข้อมูลลงไฟล์ครบก่อนคืนค่า · Dashboard ใช้ logger ตัวเดียว เติม prefix `<title>/` ให้ชื่อ series

## Web

`WebServer.publish(img)` ถูกเรียกจากหน้าต่างทุกเฟรม แต่เข้ารหัส JPEG ไม่เกิน `fps` · client แต่ละตัวรอเฟรมใหม่ด้วย `threading.Condition` · ถ้าไม่มีเฟรมใหม่ภายใน 1/fps (headless หรือหน้าต่าง pause) server วาดเฟรมเองด้วย `_do_render()` ภายใต้ lock

## เมาส์และปุ่ม

- `MouseTracker` เก็บตำแหน่ง (tooltip) และเก็บ event คลิก/ลากเข้าคิว · `_display_and_handle()` ดึงคิว (`drain()`) หลัง `waitKey` แล้วส่งให้ `_handle_mouse()`
- ลากซ้าย = pan, ลากขวา = กรอบเลือก (`Renderer.selection`), ดับเบิลคลิก = live
- Dashboard แปลงพิกัดเป็นของช่องใต้เมาส์ และล็อกช่องไว้ระหว่างลาก
- ไม่ใช้ล้อเมาส์: ใน `window_QT.cpp` ของ OpenCV event ล้อทั้งส่งเข้า callback และเรียก `scaleView` (ขยายภาพแบบ pixel) ซึ่งปิดไม่ได้

## Frame timing

`FrameTimer.tick()` คำนวณเวลาที่เหลือของเฟรมแล้วเรียก `cv2.waitKey` เท่าที่จำเป็น

- `ADAPTIVE` (ค่าเริ่มต้น): `waitKey(remaining)` เบา CPU
- `HYBRID`: sleep แล้ว busy-wait ช่วงสุดท้าย แม่นที่สุด
- `UNLIMITED`: ไม่หน่วง

บน Windows `apply_platform_fixes()` ตั้ง timer resolution ผ่าน `NtSetTimerResolution` (ปกติ 15.6 ms ทำให้ `waitKey(1)` จริงๆ รอ ~16 ms) และ `SetProcessDpiAwareness(2)` ให้ภาพไม่เบลอ · `cleanup_platform()` คืนค่า timer

## ทดสอบ

- `tests/` ใช้ pytest ไม่เปิดหน้าต่าง (`conftest.py` ตั้ง `LIVEPLOT_SCALE=1` ให้ผลคงที่)
- serial ทดสอบผ่าน pty (POSIX), UDP และเว็บผ่าน localhost จริง
- ฟีเจอร์ที่เกี่ยวกับหน้าจอ ทดสอบเพิ่มด้วยหน้าต่างจริงก่อน merge
- `docs/make_images.py` สร้างภาพใน README แบบ offscreen และ deterministic
