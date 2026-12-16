"""Tkinter 串口温度界面；后台收包，主线程绘图。"""

import argparse
from collections import deque
import ctypes
import queue
import sys
import time
import tkinter as tk
from tkinter import ttk

from serial.tools import list_ports

from .monitor import Monitor, TIMEOUT_SECONDS
from .protocol import FRAME_SIZE, encode_ipv4
from .serial_io import SerialReader
from .simulator import (
    MAX_RATE_HZ,
    MAX_TEMPERATURE_CENTIDEGREES,
    MIN_RATE_HZ,
    MIN_TEMPERATURE_CENTIDEGREES,
    SimulatedBoardSender,
)


BG = "#0b1120"
CARD = "#131d30"
FIELD = "#1c2940"
LINE = "#29364d"
TEXT = "#e9f0fc"
MUTED = "#94a6c2"
CYAN = "#55ddcc"
BLUE = "#79b8ff"
RED = "#ff657a"
AMBER = "#f7c66d"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "sans-serif"
MONO = "Consolas" if sys.platform == "win32" else "monospace"
HEX_PLACEHOLDER = " ".join(["--"] * FRAME_SIZE)


class TemperatureApp:
    def __init__(
        self,
        root: tk.Tk,
        *,
        demo: bool = False,
        simulator: bool = False,
    ) -> None:
        self.root = root
        self.monitor = Monitor()
        self.reader: SerialReader | None = None
        self.sim_sender: SimulatedBoardSender | None = None
        self.history: deque[tuple[float, float]] = deque(maxlen=12000)
        self.sim_send_times: deque[float] = deque(maxlen=300)
        self._opening = False
        self._closing = False
        self._sim_opening = False
        self._sim_stopping = False
        self._sim_fault: str | None = None
        self._destroying = False
        self._after_id: str | None = None
        self._last_chart_draw = 0.0
        self._previous_state = ""
        self._port_devices: dict[str, str] = {}
        self._active_connection = ""
        self._active_port: str | None = None
        self._active_sim_port: str | None = None
        self._sim_frames = 0
        self._sim_bytes = 0
        self._sim_last_frame = b""
        self.port_var = tk.StringVar()
        self.baud_var = tk.StringVar(value="115200")
        self.demo_var = tk.BooleanVar(value=demo)
        self.demo_mode_var = tk.StringVar(value="正常发送")
        self.sim_port_var = tk.StringVar()
        self.sim_rate_var = tk.IntVar(value=10)
        self.sim_temperature_var = tk.DoubleVar(value=50.0)
        self.sim_ip_var = tk.StringVar(value="0.0.0.0")

        root.title("AX8860P · 温度监视与主板模拟器")
        root.configure(bg=BG)
        root.geometry("1100x880")
        root.minsize(940, 740)
        root.protocol("WM_DELETE_WINDOW", self._quit)
        self._configure_styles()
        self._build_page_shell()
        self._build_ui()
        self._build_simulator_page()
        self._refresh_ports()
        self._update_mode()
        self._update_simulator_settings()
        self._refresh_simulator_ip(update_sender=False)
        self.sim_ip_var.trace_add("write", self._on_simulator_ip_changed)
        self._tick()
        if simulator:
            self.notebook.select(self.simulator_page)
        if demo:
            root.after(100, self._open)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=FIELD, background=FIELD,
                        foreground=TEXT, arrowcolor=MUTED, bordercolor=LINE,
                        lightcolor=LINE, darkcolor=LINE, padding=7,
                        insertcolor=TEXT, font=(FONT, 10))
        style.map("TCombobox", fieldbackground=[("readonly", FIELD), ("disabled", CARD)],
                  foreground=[("disabled", MUTED), ("readonly", TEXT)],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        style.configure("TButton", background=FIELD, foreground=TEXT,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                        font=(FONT, 10), padding=(15, 8))
        style.map("TButton", background=[("active", "#304461"), ("disabled", CARD)],
                  foreground=[("disabled", MUTED)])
        style.configure("Accent.TButton", background=CYAN, foreground=BG,
                        bordercolor=CYAN, lightcolor=CYAN, darkcolor=CYAN)
        style.map("Accent.TButton", background=[("active", "#8cf0e1"), ("disabled", FIELD)],
                  foreground=[("disabled", MUTED)])
        style.configure("TCheckbutton", background=CARD, foreground=MUTED,
                        font=(FONT, 10), padding=0)
        style.map("TCheckbutton", background=[("active", CARD)],
                  foreground=[("disabled", "#65738a"), ("active", TEXT)])
        style.configure("TNotebook", background=BG, borderwidth=0,
                        lightcolor=BG, darkcolor=BG)
        style.configure("TNotebook.Tab", background=CARD, foreground=MUTED,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                        font=(FONT, 10), padding=(22, 9))
        style.map("TNotebook.Tab",
                  background=[("selected", FIELD), ("active", "#202f48")],
                  foreground=[("selected", CYAN), ("active", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#36516c")
        self.root.option_add("*TCombobox*Listbox.font", (FONT, 10))

    @staticmethod
    def _label(parent: tk.Widget, text: str, *, size: int = 10,
               color: str = TEXT, bold: bool = False, **kwargs) -> tk.Label:
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color,
                        font=(FONT, size, "bold" if bold else "normal"), **kwargs)

    @staticmethod
    def _card(parent: tk.Widget) -> tk.Frame:
        return tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)

    def _build_page_shell(self) -> None:
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        self.monitor_page = tk.Frame(self.notebook, bg=BG)
        self.simulator_page = tk.Frame(self.notebook, bg=BG)
        self.notebook.add(self.monitor_page, text="温度监视")
        self.notebook.add(self.simulator_page, text="主板模拟")

    def _build_ui(self) -> None:
        body = tk.Frame(self.monitor_page, bg=BG)
        body.pack(fill="both", expand=True, padx=26, pady=16)
        header = tk.Frame(body, bg=BG)
        header.pack(fill="x", pady=(0, 14))
        self._label(header, "AX", size=18, color=CYAN, bold=True).pack(side="left", padx=(0, 12))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left")
        self._label(titles, "AX8860P  温度监视器", size=19, bold=True).pack(anchor="w")
        self._label(titles, "NPU TEMPERATURE  /  UART", size=9, color=MUTED).pack(anchor="w", pady=(3, 0))
        self.mode_label = self._label(header, "串口模式", color=MUTED)
        self.mode_label.pack(side="right")

        controls = self._card(body)
        controls.pack(fill="x", pady=(0, 14))
        inner = tk.Frame(controls, bg=CARD)
        inner.pack(fill="x", padx=18, pady=10)
        inner.columnconfigure(0, weight=1)
        self._label(inner, "串口设备", color=MUTED, size=9).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self._label(inner, "波特率", color=MUTED, size=9).grid(row=0, column=2, sticky="w", padx=(16, 0), pady=(0, 6))
        self.port_combo = ttk.Combobox(inner, textvariable=self.port_var, state="readonly", width=35)
        self.port_combo.grid(row=1, column=0, sticky="ew")
        self.refresh_button = ttk.Button(inner, text="刷新", command=self._refresh_ports)
        self.refresh_button.grid(row=1, column=1, padx=(8, 0))
        self.baud_combo = ttk.Combobox(inner, textvariable=self.baud_var, width=11,
                                      values=("9600", "19200", "38400", "57600", "115200",
                                              "230400", "460800", "921600"))
        self.baud_combo.grid(row=1, column=2, padx=(16, 18))
        self.open_button = ttk.Button(inner, text="打开串口", style="Accent.TButton", command=self._open)
        self.open_button.grid(row=1, column=3)
        self.close_button = ttk.Button(inner, text="关闭串口", command=self._close, state="disabled")
        self.close_button.grid(row=1, column=4, padx=(8, 0))
        options = tk.Frame(inner, bg=CARD)
        options.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(12, 0))
        self.demo_check = ttk.Checkbutton(options, text="模拟数据", variable=self.demo_var,
                                          command=self._update_mode)
        self.demo_check.pack(side="left")
        self.demo_combo = ttk.Combobox(options, textvariable=self.demo_mode_var, width=11,
                                      values=("正常发送", "停止发送", "仅发送坏帧"), state="disabled")
        self.demo_combo.pack(side="left", padx=(12, 0))
        self.demo_combo.bind("<<ComboboxSelected>>", self._change_demo_mode)
        self._label(options, "8 数据位  ·  无校验  ·  1 停止位  ·  无流控", color=MUTED, size=9).pack(side="right")

        readings = tk.Frame(body, bg=BG)
        readings.pack(fill="x", pady=(0, 10))
        readings.columnconfigure(0, weight=5)
        readings.columnconfigure(1, weight=4)
        temperature_card = self._card(readings)
        temperature_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        temp_inner = tk.Frame(temperature_card, bg=CARD)
        temp_inner.pack(fill="both", expand=True, padx=20, pady=12)
        top = tk.Frame(temp_inner, bg=CARD)
        top.pack(fill="x")
        self._label(top, "最高 NPU 温度", bold=True).pack(side="left")
        self.status_badge = self._label(top, "●  未连接", size=9, color=MUTED)
        self.status_badge.pack(side="right")
        readout = tk.Frame(temp_inner, bg=CARD)
        readout.pack(fill="x", pady=(2, 0))
        self.temperature_label = tk.Label(readout, text="--", bg=CARD, fg=MUTED,
                                          font=("Segoe UI", 58, "bold"), anchor="w")
        self.temperature_label.pack(side="left")
        self.unit_label = self._label(readout, "°C", size=22, color=MUTED)
        self.unit_label.pack(side="left", anchor="s", padx=(8, 0), pady=(0, 18))
        ip_box = tk.Frame(
            readout,
            bg=FIELD,
            highlightbackground=LINE,
            highlightthickness=1,
        )
        ip_box.pack(side="right", padx=(12, 0), pady=(9, 12))
        self._label(ip_box, "设备 IPv4", size=8, color=MUTED).pack(
            anchor="w", padx=12, pady=(8, 1)
        )
        self.ip_label = tk.Label(
            ip_box,
            text="--",
            bg=FIELD,
            fg=MUTED,
            font=(MONO, 15, "bold"),
            anchor="w",
        )
        self.ip_label.pack(anchor="w", padx=12)
        self.ip_note = self._label(ip_box, "等待有效帧", size=8, color=MUTED)
        self.ip_note.pack(anchor="w", padx=12, pady=(1, 8))
        self.reading_note = self._label(temp_inner, "打开串口后等待有效温度帧", size=9, color=MUTED, anchor="w")
        self.reading_note.pack(fill="x")
        age_row = tk.Frame(temp_inner, bg=CARD)
        age_row.pack(fill="x", pady=(10, 6))
        self._label(age_row, "距上次有效帧", size=9, color=MUTED).pack(side="left")
        self.age_label = self._label(age_row, "--", size=9, color=MUTED)
        self.age_label.pack(side="right")
        self.freshness_canvas = tk.Canvas(temp_inner, height=4, bg=FIELD, highlightthickness=0)
        self.freshness_canvas.pack(fill="x")

        diagnostics = self._card(readings)
        diagnostics.grid(row=0, column=1, sticky="nsew")
        diag_inner = tk.Frame(diagnostics, bg=CARD)
        diag_inner.pack(fill="both", expand=True, padx=20, pady=10)
        self._label(diag_inner, "接收与校验", bold=True).pack(anchor="w", pady=(0, 6))
        self.stat_labels: dict[str, tk.Label] = {}
        for key, title in (("valid", "有效帧"), ("crc", "CRC 错误"),
                           ("discarded", "丢弃字节"), ("bytes", "接收字节")):
            row = tk.Frame(diag_inner, bg=CARD)
            row.pack(fill="x", pady=2)
            self._label(row, title, size=9, color=MUTED).pack(side="left")
            value = self._label(row, "0", size=11, color=CYAN if key == "valid" else TEXT)
            value.pack(side="right")
            self.stat_labels[key] = value
        self._label(diag_inner, "最近有效帧  /  HEX", size=8, color=MUTED).pack(anchor="w", pady=(8, 4))
        self.hex_label = tk.Label(diag_inner, text=HEX_PLACEHOLDER, bg=CARD, fg=TEXT,
                                  font=(MONO, 12), anchor="w")
        self.hex_label.pack(fill="x")

        bottom = tk.Frame(body, bg=BG)
        bottom.pack(side="bottom", fill="x", pady=(8, 0))
        footer = tk.Frame(bottom, bg=BG)
        footer.pack(fill="x")
        self.connection_label = self._label(footer, "未连接", size=9, color=MUTED)
        self.connection_label.pack(side="left")
        self._label(footer, "CRC-8 / 0x07  ·  有效帧超时 1.0 s", size=9, color=MUTED).pack(side="right")
        self.message_label = self._label(bottom, "选择串口和波特率，然后打开连接。", size=9,
                                         color=MUTED, anchor="w", justify="left", wraplength=990)
        self.message_label.pack(fill="x", pady=(4, 0))
        body.bind("<Configure>", lambda event: self.message_label.configure(wraplength=max(200, event.width - 8)))

        chart_card = self._card(body)
        chart_card.pack(fill="both", expand=True)
        chart_title = tk.Frame(chart_card, bg=CARD)
        chart_title.pack(fill="x", padx=20, pady=(12, 0))
        self._label(chart_title, "温度趋势", bold=True).pack(side="left")
        self._label(chart_title, "最近 60 秒  ·  °C", size=9, color=MUTED).pack(side="right")
        self.chart = tk.Canvas(chart_card, bg=CARD, highlightthickness=0, height=165)
        self.chart.pack(fill="both", expand=True, padx=10, pady=(8, 10))
        self.chart.bind("<Configure>", lambda _event: self._draw_chart(time.monotonic()))

    def _build_simulator_page(self) -> None:
        body = tk.Frame(self.simulator_page, bg=BG)
        body.pack(fill="both", expand=True, padx=26, pady=20)

        header = tk.Frame(body, bg=BG)
        header.pack(fill="x", pady=(0, 18))
        self._label(header, "AX", size=18, color=AMBER, bold=True).pack(side="left", padx=(0, 12))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left")
        self._label(titles, "AX8860P  主板模拟器", size=19, bold=True).pack(anchor="w")
        self._label(titles, "BOARD SIMULATOR  /  UART TX", size=9, color=MUTED).pack(anchor="w", pady=(3, 0))
        self.sim_header_badge = self._label(header, "●  待机", color=MUTED)
        self.sim_header_badge.pack(side="right")

        connection = self._card(body)
        connection.pack(fill="x", pady=(0, 14))
        connection_inner = tk.Frame(connection, bg=CARD)
        connection_inner.pack(fill="x", padx=18, pady=14)
        connection_inner.columnconfigure(0, weight=1)
        self._label(connection_inner, "发送串口设备", color=MUTED, size=9).grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )
        self.sim_port_combo = ttk.Combobox(
            connection_inner, textvariable=self.sim_port_var, state="readonly", width=35
        )
        self.sim_port_combo.grid(row=1, column=0, sticky="ew")
        self.sim_refresh_button = ttk.Button(
            connection_inner, text="刷新", command=self._refresh_ports
        )
        self.sim_refresh_button.grid(row=1, column=1, padx=(8, 0))
        self.sim_start_button = ttk.Button(
            connection_inner, text="开始发送", style="Accent.TButton", command=self._start_simulator
        )
        self.sim_start_button.grid(row=1, column=2, padx=(16, 8))
        self.sim_stop_button = ttk.Button(
            connection_inner, text="停止发送", command=self._stop_simulator, state="disabled"
        )
        self.sim_stop_button.grid(row=1, column=3)
        self._label(
            connection_inner,
            "115200  ·  8N1  ·  无流控  ·  A5 5A 温度 + IPv4 · 9 字节",
            color=MUTED,
            size=9,
        ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(9, 0))

        content = tk.Frame(body, bg=BG)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=6, uniform="sim")
        content.columnconfigure(1, weight=5, uniform="sim")
        content.rowconfigure(0, weight=1)

        settings_card = self._card(content)
        settings_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        settings = tk.Frame(settings_card, bg=CARD)
        settings.pack(fill="both", expand=True, padx=20, pady=16)
        title_row = tk.Frame(settings, bg=CARD)
        title_row.pack(fill="x", pady=(0, 16))
        self._label(title_row, "模拟工况", bold=True).pack(side="left")
        self._label(title_row, "运行中可实时调节", size=9, color=MUTED).pack(side="right")

        frequency_row = tk.Frame(settings, bg=CARD)
        frequency_row.pack(fill="x")
        self._label(frequency_row, "发送频率", size=10).pack(side="left")
        self.sim_rate_value = self._label(frequency_row, "", size=12, color=CYAN, bold=True)
        self.sim_rate_value.pack(side="right")
        self.sim_rate_scale = tk.Scale(
            settings,
            from_=MIN_RATE_HZ,
            to=MAX_RATE_HZ,
            resolution=1,
            orient="horizontal",
            variable=self.sim_rate_var,
            command=self._update_simulator_settings,
            showvalue=False,
            bg=CARD,
            fg=TEXT,
            troughcolor=FIELD,
            activebackground=CYAN,
            highlightthickness=0,
            bd=0,
            sliderlength=18,
        )
        self.sim_rate_scale.pack(fill="x", pady=(5, 0))
        range_row = tk.Frame(settings, bg=CARD)
        range_row.pack(fill="x")
        self._label(range_row, f"{MIN_RATE_HZ} Hz", size=8, color=MUTED).pack(side="left")
        self._label(range_row, f"{MAX_RATE_HZ} Hz", size=8, color=MUTED).pack(side="right")

        tk.Frame(settings, bg=LINE, height=1).pack(fill="x", pady=(17, 12))
        ip_header = tk.Frame(settings, bg=CARD)
        ip_header.pack(fill="x")
        self._label(ip_header, "模拟 IPv4 地址", size=10).pack(side="left")
        self.sim_ip_state = self._label(ip_header, "", size=9, color=MUTED)
        self.sim_ip_state.pack(side="right")
        ip_field = tk.Frame(
            settings,
            bg=FIELD,
            highlightbackground=LINE,
            highlightthickness=1,
        )
        ip_field.pack(fill="x", pady=(6, 0))
        self.sim_ip_entry = tk.Entry(
            ip_field,
            textvariable=self.sim_ip_var,
            bg=FIELD,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground="#36516c",
            selectforeground=TEXT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=(MONO, 12),
        )
        self.sim_ip_entry.pack(fill="x", padx=11, pady=8)
        self._label(
            settings,
            "填写点分十进制 IPv4；留空或 0.0.0.0 将发送 00 00 00 00。",
            size=8,
            color=MUTED,
            anchor="w",
        ).pack(fill="x", pady=(5, 0))

        tk.Frame(settings, bg=LINE, height=1).pack(fill="x", pady=(14, 10))
        temperature_row = tk.Frame(settings, bg=CARD)
        temperature_row.pack(fill="x")
        self._label(temperature_row, "温度", size=10).pack(side="left")
        self.sim_temperature_value = self._label(
            temperature_row, "", size=12, color=BLUE, bold=True
        )
        self.sim_temperature_value.pack(side="right")
        min_temperature = MIN_TEMPERATURE_CENTIDEGREES / 100
        max_temperature = MAX_TEMPERATURE_CENTIDEGREES / 100
        self.sim_temperature_scale = tk.Scale(
            settings,
            from_=min_temperature,
            to=max_temperature,
            resolution=0.1,
            orient="horizontal",
            variable=self.sim_temperature_var,
            command=self._update_simulator_settings,
            showvalue=False,
            bg=CARD,
            fg=TEXT,
            troughcolor=FIELD,
            activebackground=BLUE,
            highlightthickness=0,
            bd=0,
            sliderlength=18,
        )
        self.sim_temperature_scale.pack(fill="x", pady=(5, 0))
        temperature_range = tk.Frame(settings, bg=CARD)
        temperature_range.pack(fill="x")
        self._label(
            temperature_range, f"{min_temperature:.1f} °C", size=8, color=MUTED
        ).pack(side="left")
        self._label(
            temperature_range, f"{max_temperature:.1f} °C", size=8, color=MUTED
        ).pack(side="right")

        simulated = tk.Frame(settings, bg=FIELD, highlightbackground=LINE, highlightthickness=1)
        simulated.pack(fill="x", pady=(20, 0))
        simulated_inner = tk.Frame(simulated, bg=FIELD)
        simulated_inner.pack(fill="x", padx=14, pady=11)
        simulated_left = tk.Frame(simulated_inner, bg=FIELD)
        simulated_left.pack(side="left")
        self._label(simulated_left, "生成的协议帧", size=8, color=MUTED).pack(anchor="w")
        self.sim_temperature_label = self._label(
            simulated_left, "--", size=23, color=CYAN, bold=True
        )
        self.sim_temperature_label.pack(anchor="w")
        self.sim_packet_rate_label = self._label(simulated_inner, "", size=9, color=MUTED)
        self.sim_packet_rate_label.pack(side="right", anchor="s")

        info = self._label(
            settings,
            "温度与模拟 IPv4 会实时写入 9 字节协议帧；参数修改后从下一帧开始生效。",
            size=9,
            color=MUTED,
            anchor="w",
            justify="left",
            wraplength=500,
        )
        info.pack(fill="x", pady=(12, 0))

        telemetry_card = self._card(content)
        telemetry_card.grid(row=0, column=1, sticky="nsew")
        telemetry = tk.Frame(telemetry_card, bg=CARD)
        telemetry.pack(fill="both", expand=True, padx=20, pady=16)
        transmit_row = tk.Frame(telemetry, bg=CARD)
        transmit_row.pack(fill="x", pady=(0, 12))
        self._label(transmit_row, "发送状态", bold=True).pack(side="left")
        self.sim_status_badge = self._label(transmit_row, "●  未启动", size=9, color=MUTED)
        self.sim_status_badge.pack(side="right")

        stats = tk.Frame(telemetry, bg=CARD)
        stats.pack(fill="x")
        stats.columnconfigure(0, weight=1)
        stats.columnconfigure(1, weight=1)
        self.sim_stat_labels: dict[str, tk.Label] = {}
        for index, (key, title) in enumerate(
            (
                ("frames", "已发送帧"),
                ("rate", "实际频率"),
                ("bytes", "已发送字节"),
                ("temp", "当前温度"),
            )
        ):
            cell = tk.Frame(stats, bg=FIELD, highlightbackground=LINE, highlightthickness=1)
            cell.grid(
                row=index // 2,
                column=index % 2,
                sticky="nsew",
                padx=(0, 5) if index % 2 == 0 else (5, 0),
                pady=(0, 8) if index < 2 else 0,
            )
            self._label(cell, title, size=8, color=MUTED).pack(anchor="w", padx=11, pady=(8, 0))
            value = self._label(
                cell,
                "--",
                size=14,
                color=CYAN if key in {"frames", "rate"} else TEXT,
                bold=True,
            )
            value.pack(anchor="w", padx=11, pady=(1, 8))
            self.sim_stat_labels[key] = value

        self._label(telemetry, "当前报文  /  HEX", size=8, color=MUTED).pack(
            anchor="w", pady=(13, 5)
        )
        self.sim_hex_label = tk.Label(
            telemetry,
            text=HEX_PLACEHOLDER,
            bg=FIELD,
            fg=TEXT,
            font=(MONO, 13),
            anchor="w",
            padx=11,
            pady=9,
        )
        self.sim_hex_label.pack(fill="x")

        route = tk.Frame(telemetry, bg=CARD)
        route.pack(side="bottom", fill="x", pady=(18, 0))
        self._label(route, "主板模拟器", size=9, color=MUTED).pack(side="left")
        self._label(route, "  →  ", size=12, color=AMBER).pack(side="left")
        self._label(route, "STM32 温度 / IPv4 接收", size=9, color=MUTED).pack(side="left")
        self._label(route, "单工发送", size=8, color=MUTED).pack(side="right")

        self.sim_message_label = self._label(
            body,
            "填写模拟 IPv4、选择 USB 串口，然后开始发送九字节协议帧。",
            size=9,
            color=MUTED,
            anchor="w",
            justify="left",
            wraplength=1010,
        )
        self.sim_message_label.pack(fill="x", pady=(12, 0))
        body.bind(
            "<Configure>",
            lambda event: self.sim_message_label.configure(wraplength=max(200, event.width - 8)),
        )

    def _refresh_ports(self) -> None:
        selected = self._port_devices.get(self.port_var.get())
        selected_sim = self._port_devices.get(self.sim_port_var.get())
        try:
            ports = sorted(list_ports.comports(), key=lambda port: port.device)
        except OSError as exc:
            self.message_label.configure(text=f"刷新串口失败：{exc}", fg=RED)
            self.sim_message_label.configure(text=f"刷新串口失败：{exc}", fg=RED)
            return
        self._port_devices = {f"{port.device}  ·  {port.description}": port.device for port in ports}
        values = tuple(self._port_devices)
        self.port_combo.configure(values=values)
        self.sim_port_combo.configure(values=values)
        match = next((label for label, device in self._port_devices.items() if device == selected), None)
        sim_match = next(
            (label for label, device in self._port_devices.items() if device == selected_sim),
            None,
        )
        self.port_var.set(match or (values[0] if values else "未发现串口，请连接设备后刷新"))
        self.sim_port_var.set(
            sim_match or (values[0] if values else "未发现串口，请连接设备后刷新")
        )
        if not values and not self.demo_var.get():
            self.message_label.configure(text="未发现串口。连接 USB 串口设备后点击刷新，也可勾选模拟数据检查界面。", fg=MUTED)
            self.sim_message_label.configure(
                text="未发现串口。模拟器需要连接 USB 串口设备后才能对外发送数据。",
                fg=RED,
            )

    def _update_mode(self) -> None:
        demo = self.demo_var.get()
        self.port_combo.configure(state="disabled" if demo else "readonly")
        self.refresh_button.configure(state="disabled" if demo else "normal")
        self.baud_combo.configure(state="disabled" if demo else "normal")
        self.demo_combo.configure(state="readonly" if demo else "disabled")
        self.mode_label.configure(text="●  模拟模式" if demo else "串口模式", fg=AMBER if demo else MUTED)
        self.open_button.configure(text="开始模拟" if demo else "打开串口")
        self.close_button.configure(text="停止模拟" if demo else "关闭串口")
        if demo:
            self.message_label.configure(text="模拟模式：可切换停止发送或仅发送坏帧，验证 1 秒超时和有效帧恢复。", fg=MUTED)

    def _change_demo_mode(self, _event=None) -> None:
        if self.reader and self.reader.demo:
            self.reader.set_demo_mode({"正常发送": "normal", "停止发送": "silence",
                                       "仅发送坏帧": "corrupt"}[self.demo_mode_var.get()])

    def _refresh_simulator_ip(self, *, update_sender: bool) -> bool:
        text = self.sim_ip_var.get().strip()
        try:
            packed = encode_ipv4(text)
        except ValueError:
            self.sim_ip_state.configure(text="IPv4 格式无效", fg=RED)
            return False
        display = ".".join(str(value) for value in packed)
        packed_hex = packed.hex(" ").upper()
        self.sim_ip_state.configure(
            text=f"{display} · {packed_hex}",
            fg=BLUE if any(packed) else MUTED,
        )
        if update_sender and self.sim_sender is not None:
            self.sim_sender.set_ipv4(text or "0.0.0.0")
        return True

    def _on_simulator_ip_changed(self, *_args) -> None:
        valid = self._refresh_simulator_ip(update_sender=True)
        if self.sim_sender is not None:
            if valid:
                self.sim_message_label.configure(
                    text="模拟 IP 已更新，将从下一帧开始使用。",
                    fg=MUTED,
                )
            else:
                self.sim_message_label.configure(
                    text="模拟 IP 格式无效；发送线程继续使用上一次有效地址。",
                    fg=RED,
                )
        elif valid and self._sim_fault and "IPv4" in self._sim_fault:
            self._sim_fault = None
            self.sim_message_label.configure(text="模拟 IP 格式有效。", fg=MUTED)

    def _update_simulator_settings(self, _value=None) -> None:
        rate = min(MAX_RATE_HZ, max(MIN_RATE_HZ, int(self.sim_rate_var.get())))
        temperature_c = min(
            MAX_TEMPERATURE_CENTIDEGREES / 100,
            max(MIN_TEMPERATURE_CENTIDEGREES / 100, float(self.sim_temperature_var.get())),
        )
        centidegrees = round(temperature_c * 100)
        self.sim_rate_value.configure(text=f"{rate} Hz")
        self.sim_temperature_value.configure(text=f"{temperature_c:.1f} °C")
        self.sim_temperature_label.configure(text=f"{centidegrees / 100:.2f} °C")
        self.sim_packet_rate_label.configure(
            text=f"{rate * FRAME_SIZE} B/s · {FRAME_SIZE} B/帧"
        )
        if self.sim_sender is not None:
            if rate != self.sim_sender.rate_hz:
                self.sim_send_times.clear()
            self.sim_sender.set_rate_hz(rate)
            self.sim_sender.set_temperature_centidegrees(centidegrees)

    def _set_simulator_controls(self, sending: bool) -> None:
        self.sim_port_combo.configure(state="disabled" if sending else "readonly")
        self.sim_refresh_button.configure(state="disabled" if sending else "normal")
        self.sim_start_button.configure(state="disabled" if sending else "normal")
        self.sim_stop_button.configure(state="normal" if sending else "disabled")

    def _start_simulator(self) -> None:
        if self.sim_sender is not None:
            return
        port = self._port_devices.get(self.sim_port_var.get())
        if not port:
            self._sim_fault = "没有可用串口。连接 USB 串口设备后点击刷新。"
            self.sim_message_label.configure(text=self._sim_fault, fg=RED)
            return
        if self._active_port == port:
            self._sim_fault = f"{port} 正被温度监视页面占用，请先关闭监视连接。"
            self.sim_message_label.configure(text=self._sim_fault, fg=RED)
            return
        if not self._refresh_simulator_ip(update_sender=False):
            self._sim_fault = "模拟 IPv4 格式无效，请输入如 10.126.29.209 的地址，或填写 0.0.0.0。"
            self.sim_message_label.configure(text=self._sim_fault, fg=RED)
            return
        self._update_simulator_settings()
        self._sim_frames = 0
        self._sim_bytes = 0
        self._sim_last_frame = b""
        self.sim_send_times.clear()
        self._sim_opening = True
        self._sim_stopping = False
        self._sim_fault = None
        self._active_sim_port = port
        self.sim_sender = SimulatedBoardSender(
            port,
            rate_hz=int(self.sim_rate_var.get()),
            temperature_centidegrees=round(float(self.sim_temperature_var.get()) * 100),
            ipv4=self.sim_ip_var.get().strip() or "0.0.0.0",
        )
        self._set_simulator_controls(True)
        self.sim_message_label.configure(text=f"正在打开 {port}…", fg=MUTED)
        self.sim_sender.start()

    def _stop_simulator(self) -> None:
        if self.sim_sender is None or self._sim_stopping:
            return
        self._sim_stopping = True
        self._sim_opening = False
        self.sim_stop_button.configure(state="disabled")
        self.sim_message_label.configure(text="正在停止模拟发送…", fg=MUTED)
        self.sim_sender.stop()

    def _drain_simulator_events(self) -> None:
        sender = self.sim_sender
        if sender is None:
            return
        for _ in range(4096):
            try:
                event = sender.events.get_nowait()
            except queue.Empty:
                break
            if event.kind == "opened" and not self._sim_stopping:
                self._sim_opening = False
            elif event.kind == "sent" and not self._sim_stopping:
                self._sim_opening = False
                self._sim_frames += 1
                self._sim_bytes += len(event.raw)
                self._sim_last_frame = event.raw
                self.sim_send_times.append(event.timestamp)
            elif event.kind == "error" and not self._sim_stopping:
                self._sim_opening = False
                self._sim_fault = f"模拟发送失败：{event.message}"
            elif event.kind == "stopped":
                self.sim_sender = None
                self._sim_opening = False
                was_stopping = self._sim_stopping
                self._sim_stopping = False
                self._active_sim_port = None
                self._set_simulator_controls(False)
                if self._sim_fault:
                    self.sim_message_label.configure(text=self._sim_fault, fg=RED)
                elif was_stopping:
                    self.sim_message_label.configure(text="模拟发送已停止。", fg=MUTED)
                break

    def _render_simulator_state(self, now: float) -> None:
        while self.sim_send_times and self.sim_send_times[0] < now - 3.0:
            self.sim_send_times.popleft()
        actual_rate = "--"
        if len(self.sim_send_times) >= 2:
            elapsed = self.sim_send_times[-1] - self.sim_send_times[0]
            if elapsed > 0:
                actual_rate = f"{(len(self.sim_send_times) - 1) / elapsed:.1f} Hz"

        if self._sim_fault:
            badge, color = "●  发送失败", RED
        elif self._sim_opening:
            badge, color = "●  正在连接", AMBER
        elif self.sim_sender is not None:
            badge, color = "●  正在发送", CYAN
        else:
            badge, color = "●  待机", MUTED
        self.sim_header_badge.configure(text=badge, fg=color)
        self.sim_status_badge.configure(text=badge, fg=color)

        temperature = (
            f"{int.from_bytes(self._sim_last_frame[2:4], 'little', signed=True) / 100:.2f} °C"
            if len(self._sim_last_frame) == FRAME_SIZE
            else "--"
        )
        self.sim_stat_labels["frames"].configure(text=f"{self._sim_frames:,}")
        self.sim_stat_labels["rate"].configure(text=actual_rate)
        self.sim_stat_labels["bytes"].configure(text=f"{self._sim_bytes:,}")
        self.sim_stat_labels["temp"].configure(text=temperature)
        self.sim_hex_label.configure(
            text=self._sim_last_frame.hex(" ").upper()
            if self._sim_last_frame
            else HEX_PLACEHOLDER
        )

    def _set_controls_busy(self, busy: bool) -> None:
        self.demo_check.configure(state="disabled" if busy else "normal")
        if busy:
            self.port_combo.configure(state="disabled")
            self.baud_combo.configure(state="disabled")
            self.refresh_button.configure(state="disabled")
            self.open_button.configure(state="disabled")
            self.close_button.configure(state="normal")
        else:
            self._update_mode()
            self.open_button.configure(state="normal")
            self.close_button.configure(state="disabled")

    def _open(self) -> None:
        if self.reader is not None:
            return
        demo = self.demo_var.get()
        port = self._port_devices.get(self.port_var.get())
        if not demo and not port:
            self.message_label.configure(text="没有可用串口，请连接设备后点击刷新。", fg=RED)
            return
        if not demo and self._active_sim_port == port:
            self.message_label.configure(
                text=f"{port} 正被主板模拟页面占用，请先停止模拟发送。",
                fg=RED,
            )
            return
        try:
            baudrate = int(self.baud_var.get().strip())
            if not 0 < baudrate <= 4_000_000:
                raise ValueError
        except ValueError:
            self.message_label.configure(text="请输入 1～4000000 之间的整数波特率，协议默认值为 115200。", fg=RED)
            return
        self.monitor.close()
        self.history.clear()
        self._opening = True
        self._closing = False
        self._previous_state = ""
        self._active_port = None if demo else port
        self._active_connection = "模拟数据  ·  10 帧/s" if demo else f"{port}  ·  {baudrate} baud  ·  8N1"
        self.reader = SerialReader(port or "demo", baudrate, demo=demo)
        self._change_demo_mode()
        self._set_controls_busy(True)
        self.message_label.configure(text="正在打开连接…", fg=MUTED)
        self.reader.start()

    def _close(self) -> None:
        if self.reader is None or self._closing:
            return
        self._closing = True
        self._opening = False
        self.monitor.close()
        self.close_button.configure(state="disabled")
        self.message_label.configure(text="正在关闭串口…", fg=MUTED)
        self.reader.stop()

    def _drain_events(self) -> None:
        reader = self.reader
        if reader is None:
            return
        for _ in range(1024):
            try:
                event = reader.events.get_nowait()
            except queue.Empty:
                break
            if event.kind == "opened" and not self._closing:
                self._opening = False
                self.monitor.open(event.timestamp)
            elif event.kind == "data" and not self._closing and event.result is not None:
                self.monitor.receive(event.result, event.byte_count, event.timestamp)
                if event.result.frames:
                    self.history.append((event.timestamp, event.result.frames[-1].celsius))
            elif event.kind == "error" and not self._closing:
                self._opening = False
                self.monitor.fault = f"串口错误：{event.message}"
            elif event.kind == "stopped":
                self.reader = None
                self._opening = False
                was_closing = self._closing
                self._closing = False
                self._active_port = None
                self._set_controls_busy(False)
                if was_closing:
                    self.message_label.configure(text="串口已关闭。", fg=MUTED)
                break

    def _tick(self) -> None:
        if self._destroying:
            return
        self._drain_events()
        self._drain_simulator_events()
        now = time.monotonic()
        self._render_state(now)
        self._render_simulator_state(now)
        if now - self._last_chart_draw >= 0.1:
            self._draw_chart(now)
            self._last_chart_draw = now
        self._after_id = self.root.after(20, self._tick)

    def _render_state(self, now: float) -> None:
        state = "opening" if self._opening else self.monitor.state(now)
        descriptions = {
            "closed": ("--", MUTED, "●  未连接", "打开串口后等待有效温度帧"),
            "opening": ("--", AMBER, "●  正在打开", "正在连接设备…"),
            "waiting": ("--", AMBER, "●  等待数据", "等待首个通过 CRC 校验的完整帧"),
            "error": ("error", RED, "●  数据异常", "连续 1 秒未收到有效温度帧"),
            "valid": (f"{self.monitor.last_frame.celsius:.2f}" if self.monitor.last_frame else "--",
                      CYAN, "●  接收正常", "CRC 校验通过 · 四路 NPU 中的最高温度"),
        }
        value, color, badge, note = descriptions[state]
        self.temperature_label.configure(text=value, fg=color)
        self.unit_label.configure(text="" if state == "error" else "°C", fg=color)
        last_frame = self.monitor.last_frame
        if last_frame is None:
            ip_text = "--"
            ip_color = MUTED
            ip_note = "等待有效帧"
        else:
            ip_text = last_frame.ipv4
            ip_color = BLUE if state == "valid" and last_frame.has_valid_ip else MUTED
            if not last_frame.has_valid_ip:
                ip_note = "未报告有效 IP"
            else:
                ip_note = "有效 IPv4" if state == "valid" else "最近有效帧"
        self.ip_label.configure(text=ip_text, fg=ip_color)
        self.ip_note.configure(text=ip_note, fg=ip_color if state == "error" else MUTED)
        self.status_badge.configure(text=badge, fg=color)
        self.reading_note.configure(text="串口连接失败或已断开" if self.monitor.fault else note,
                                    fg=RED if state == "error" else MUTED)
        age = self.monitor.age(now)
        self.age_label.configure(text=f"{age:.2f} s" if age is not None else "--",
                                 fg=RED if state == "error" else MUTED)
        self.freshness_canvas.delete("all")
        if self.monitor.opened_at is not None:
            reference = age if age is not None else now - self.monitor.opened_at
            fraction = min(1.0, max(0.0, reference / TIMEOUT_SECONDS))
            self.freshness_canvas.create_rectangle(0, 0, self.freshness_canvas.winfo_width() * fraction,
                                                     4, fill=color, outline="")
        for key, number in (("valid", self.monitor.valid_frames), ("crc", self.monitor.crc_errors),
                            ("discarded", self.monitor.discarded_bytes), ("bytes", self.monitor.received_bytes)):
            self.stat_labels[key].configure(text=f"{number:,}", fg=RED if key == "crc" and number else (CYAN if key == "valid" else TEXT))
        self.hex_label.configure(
            text=last_frame.raw.hex(" ").upper() if last_frame else HEX_PLACEHOLDER
        )
        self.connection_label.configure(text=self._active_connection if state != "closed" else "未连接")
        if state != self._previous_state:
            if state == "error":
                self.message_label.configure(text=self.monitor.fault or "已超过 1 秒没有有效帧（无数据、CRC 错误或格式不合法均会超时）。有效数据恢复后自动恢复温度显示。", fg=RED)
            elif state == "valid":
                self.message_label.configure(text="正在接收模拟数据；可切换发送模式验证超时。" if self.demo_var.get() else "正在接收串口数据，只有 CRC 正确的完整帧才会更新温度与超时计时。", fg=MUTED)
            elif state == "waiting":
                self.message_label.configure(text="连接已打开，等待有效帧；1 秒内未收到有效帧将显示 error。", fg=MUTED)
            self._previous_state = state

    def _draw_chart(self, now: float) -> None:
        canvas = self.chart
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 100 or height < 60:
            return
        left, right, top, bottom = 58, width - 20, 12, height - 28
        cutoff = now - 60.0
        while self.history and self.history[0][0] < cutoff:
            self.history.popleft()
        samples = list(self.history)
        if samples:
            low = min(value for _, value in samples)
            high = max(value for _, value in samples)
            padding = max(2.0, (high - low) * 0.2)
            low, high = low - padding, high + padding
        else:
            low, high = 20.0, 60.0
        for index in range(5):
            y = top + (bottom - top) * index / 4
            value = high - (high - low) * index / 4
            canvas.create_line(left, y, right, y, fill=LINE, dash=(2, 5))
            canvas.create_text(left - 10, y, text=f"{value:.1f}", fill=MUTED, font=(MONO, 9), anchor="e")
        for seconds in (60, 45, 30, 15, 0):
            x = left + (60 - seconds) / 60 * (right - left)
            canvas.create_text(x, height - 12, text=f"-{seconds}s" if seconds else "现在",
                               fill=MUTED, font=(FONT, 8))
        if not samples:
            canvas.create_text((left + right) / 2, (top + bottom) / 2, text="等待有效温度数据",
                               fill=MUTED, font=(FONT, 11))
            return
        segment: list[float] = []
        previous_time: float | None = None
        last_pixel = -1
        for timestamp, value in samples:
            if previous_time is not None and timestamp - previous_time >= TIMEOUT_SECONDS:
                if len(segment) >= 4:
                    canvas.create_line(*segment, fill=CYAN, width=2)
                segment = []
                last_pixel = -1
            x = left + (timestamp - cutoff) / 60 * (right - left)
            y = bottom - (value - low) / (high - low) * (bottom - top)
            if int(x) == last_pixel and len(segment) >= 2:
                segment[-2:] = [x, y]
            else:
                segment.extend((x, y))
            last_pixel = int(x)
            previous_time = timestamp
        if len(segment) >= 4:
            canvas.create_line(*segment, fill=CYAN, width=2)
        if segment:
            x, y = segment[-2:]
            color = CYAN if self.monitor.state(now) == "valid" else MUTED
            canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline=CARD)

    def _quit(self) -> None:
        if self._destroying:
            return
        self._destroying = True
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
        if self.reader:
            self.reader.stop()
            # 正常读取最多阻塞 50 ms；避免端口驱动异常使退出无限等待。
            self.reader.join(timeout=0.3)
        if self.sim_sender:
            self.sim_sender.stop()
            # 串口写入超时为 50 ms，退出时无需等待完整发送周期。
            self.sim_sender.join(timeout=0.3)
        self.root.destroy()


def main() -> None:
    parser = argparse.ArgumentParser(description="AX8860P 温度监视与主板模拟器")
    parser.add_argument("--demo", action="store_true", help="启动后自动开始模拟数据，无需串口设备")
    parser.add_argument(
        "--simulator",
        action="store_true",
        help="启动后直接打开主板模拟页面",
    )
    args = parser.parse_args()
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    TemperatureApp(root, demo=args.demo, simulator=args.simulator)
    root.mainloop()
