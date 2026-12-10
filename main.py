import threading
import time
from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from jnius import autoclass

BluetoothAdapter = autoclass("android.bluetooth.BluetoothAdapter")
UUID = autoclass("java.util.UUID")

SPP_UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
DEVICE_NAME = "OBDII"


class OBDMonitorApp(App):
    def build(self):
        self.layout = BoxLayout(orientation="vertical", padding=30, spacing=20)

        self.status_label = Label(text="Статус: Ожидание", font_size="20sp")
        self.soc_label = Label(text="SoC (Заряд): -- %", font_size="28sp", bold=True)
        self.soh_label = Label(text="SOH (Здоровье): -- %", font_size="24sp")
        self.temp_label = Label(text="Температура батареи: -- °C", font_size="24sp")
        self.volt_label = Label(text="12В АКБ: -- В", font_size="20sp")

        self.btn = Button(
            text="Считать данные с E5",
            size_hint=(1, 0.25),
            font_size="24sp",
        )
        self.btn.bind(on_press=self.start_read_thread)

        self.layout.add_widget(self.status_label)
        self.layout.add_widget(self.soc_label)
        self.layout.add_widget(self.soh_label)
        self.layout.add_widget(self.temp_label)
        self.layout.add_widget(self.volt_label)
        self.layout.add_widget(self.btn)
        return self.layout

    def set_status(self, text):
        Clock.schedule_once(lambda dt: setattr(self.status_label, "text", text))

    def set_btn_disabled(self, disabled):
        Clock.schedule_once(lambda dt: setattr(self.btn, "disabled", disabled))

    def update_readings(self, soc=None, soh=None, temp=None, volt=None):
        def _apply(dt):
            if soc is not None:
                self.soc_label.text = f"SoC (Заряд): {soc} %"
            if soh is not None:
                self.soh_label.text = f"SOH (Здоровье): {soh} %"
            if temp is not None:
                self.temp_label.text = f"Температура батареи: {temp} °C"
            if volt is not None:
                self.volt_label.text = f"12В АКБ: {volt} В"

        Clock.schedule_once(_apply)

    def send_cmd(self, out_stream, in_stream, cmd, timeout=1.5):
        out_stream.write((cmd + "\r").encode("utf-8"))
        out_stream.flush()

        deadline = time.time() + timeout
        buf = bytearray()

        while time.time() < deadline:
            while in_stream.available() > 0:
                b = in_stream.read()
                if b != -1:
                    buf.append(b)
            text = buf.decode("utf-8", errors="ignore")
            if ">" in text:
                break
            time.sleep(0.05)

        return buf.decode("utf-8", errors="ignore").replace(">", "").strip()

    def parse_voltage_12v(self, raw):
        digits = "".join(ch for ch in raw if ch.isdigit() or ch == ".")
        try:
            val = float(digits)
            if 5.0 <= val <= 20.0:
                return f"{val:.1f}"
        except ValueError:
            pass
        return None

    def parse_soc(self, raw):
        return None

    def parse_soh(self, raw):
        return None

    def parse_temp(self, raw):
        return None

    def start_read_thread(self, instance):
        self.set_btn_disabled(True)
        threading.Thread(target=self.read_obd_data, daemon=True).start()

    def read_obd_data(self):
        socket = None
        try:
            self.set_status("Статус: Подключение к ELM327...")
            adapter = BluetoothAdapter.getDefaultAdapter()
            if not adapter or not adapter.isEnabled():
                self.set_status("Ошибка: Включите Bluetooth")
                return

            target_device = None
            bonded = adapter.getBondedDevices()
            if bonded is not None:
                for device in bonded.toArray():
                    name = device.getName()
                    if name and DEVICE_NAME in name:
                        target_device = device
                        break

            if not target_device:
                self.set_status(f"Ошибка: '{DEVICE_NAME}' не в сопряжённых")
                return

            socket = target_device.createRfcommSocketToServiceRecord(SPP_UUID)
            socket.connect()

            out_stream = socket.getOutputStream()
            in_stream = socket.getInputStream()

            self.set_status("Статус: Инициализация ELM327...")
            self.send_cmd(out_stream, in_stream, "ATZ", timeout=2.0)
            self.send_cmd(out_stream, in_stream, "ATE0")
            self.send_cmd(out_stream, in_stream, "ATL0")
            self.send_cmd(out_stream, in_stream, "ATS0")
            self.send_cmd(out_stream, in_stream, "ATSP6")

            self.set_status("Статус: Чтение данных...")
            raw_volt = self.send_cmd(out_stream, in_stream, "ATRV")
            volt = self.parse_voltage_12v(raw_volt)

            soc = self.parse_soc("")
            soh = self.parse_soh("")
            temp = self.parse_temp("")

            self.update_readings(soc=soc, soh=soh, temp=temp, volt=volt)
            self.set_status("Статус: Данные обновлены")

        except Exception as exc:
            self.set_status(f"Ошибка: {exc}")
        finally:
            if socket is not None:
                try:
                    socket.close()
                except Exception:
                    pass
            self.set_btn_disabled(False)


if __name__ == "__main__":
    OBDMonitorApp().run()
