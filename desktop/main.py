import logging
import sys
from pathlib import Path

import httpx
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import settings
from desktop.avatar import AvatarLabel, avatar_exists, avatar_file_url
from desktop.tts_player import TtsPlayer
from desktop.theme import (
    BRAND_CN,
    BRAND_EN,
    COLORS,
    COMPANION_NAME,
    STAGE_CN,
    pick_display_font,
    pick_ui_font,
    stylesheet,
)
from desktop.voice_controller import VoiceController
from desktop.waveform_widget import WaveformWidget

API_BASE = f"http://{settings.backend_host}:{settings.backend_port}"
PROACTIVE_INTERVAL_MS = 10 * 60 * 1000

STATE_LABELS = {
    "idle": "待命 · Ready",
    "recording": "录音中 · Recording...",
    "listening": "聆听中 · Listening...",
    "transcribing": "领会中 · Understanding...",
    "waiting": f"{COMPANION_NAME} 思索中 · Thinking...",
    "speaking": f"{COMPANION_NAME} 轻声细语 · Speaking...",
}


class ApiWorker(QThread):
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, method: str, path: str, json_data: dict | None = None):
        super().__init__()
        self.method = method
        self.path = path
        self.json_data = json_data

    def run(self):
        try:
            with httpx.Client(timeout=90.0) as client:
                url = f"{API_BASE}{self.path}"
                if self.method == "GET":
                    resp = client.get(url)
                elif self.method == "POST":
                    resp = client.post(url, json=self.json_data or {})
                else:
                    raise ValueError(f"Unsupported method: {self.method}")
                if resp.is_error:
                    detail = resp.text
                    try:
                        detail = resp.json().get("detail", detail)
                    except Exception:
                        pass
                    self.error.emit(str(detail))
                    return
                self.finished.emit(resp.json())
        except httpx.RequestError as exc:
            self.error.emit(str(exc))
        except Exception as exc:
            self.error.emit(str(exc))


class ChatWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.conversation_id: int | None = None
        self.workers: list[ApiWorker] = []
        self._typing_dots = 0
        self._is_waiting = False
        self._typing_active = False
        self._typing_start_pos: int | None = None
        self._low_level_ticks = 0
        self._setup_logging()

        self.tts = TtsPlayer(self)
        self.voice = VoiceController(self)
        self.typing_timer = QTimer(self)
        self.typing_timer.timeout.connect(self._animate_typing)
        self.proactive_timer = QTimer(self)
        self.proactive_timer.timeout.connect(self._check_proactive)

        self.tts.speaking_started.connect(self._on_luna_speaking)
        self.tts.speaking_finished.connect(self._on_luna_done)
        self.voice.state_changed.connect(self._on_voice_state)
        self.voice.level_changed.connect(self._on_voice_level)
        self.voice.transcribed.connect(self._on_voice_transcribed)
        self.voice.error.connect(self._on_voice_error)
        self.voice.status_message.connect(self._on_voice_status)

        self.setWindowTitle(f"{BRAND_CN} · {BRAND_EN} — 知己陪伴")
        self.resize(1120, 740)
        self._build_ui()
        self._apply_styles()
        self._check_backend()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand_bar = QWidget()
        brand_bar.setObjectName("brandBar")
        brand_bar.setFixedHeight(72)
        brand_row = QHBoxLayout(brand_bar)
        brand_row.setContentsMargins(16, 8, 20, 8)
        brand_row.setSpacing(12)

        self.brand_avatar = AvatarLabel(56)
        brand_row.addWidget(self.brand_avatar)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        title = QLabel(f"{BRAND_CN}  {BRAND_EN}")
        title.setObjectName("brandTitle")
        title.setFont(pick_display_font(20))
        subtitle = QLabel("墨香知己 · EnglishSubtitles · MandarinVoice")
        subtitle.setFont(pick_ui_font(9))
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        root.addWidget(brand_bar)

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(12, 12, 12, 12)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        sidebar = QWidget()
        sidebar.setObjectName("sidePanel")
        sidebar_layout = QVBoxLayout(sidebar)
        conv_title = QLabel("▸ 会话 · Conversations")
        conv_title.setObjectName("sectionTitle")
        conv_title.setFont(pick_ui_font(11, bold=True))
        sidebar_layout.addWidget(conv_title)

        self.conv_list = QListWidget()
        self.conv_list.itemClicked.connect(self._on_conv_selected)
        sidebar_layout.addWidget(self.conv_list)

        new_btn = QPushButton("+ 新语 · New Chat")
        new_btn.clicked.connect(self._create_conversation)
        sidebar_layout.addWidget(new_btn)

        splitter.addWidget(sidebar)

        chat_panel = QWidget()
        chat_layout = QVBoxLayout(chat_panel)

        chat_header = QWidget()
        chat_header_row = QHBoxLayout(chat_header)
        chat_header_row.setContentsMargins(0, 0, 0, 0)
        chat_header_row.setSpacing(10)
        self.chat_avatar = AvatarLabel(40)
        chat_header_row.addWidget(self.chat_avatar)
        header_text = QVBoxLayout()
        header_text.setSpacing(0)
        header = QLabel(f"与{COMPANION_NAME}闲谈 · Chat")
        header.setObjectName("headerTitle")
        header.setFont(pick_display_font(15))
        banner = QLabel("字幕 English · 配音 普通话")
        banner.setFont(pick_ui_font(9))
        header_text.addWidget(header)
        header_text.addWidget(banner)
        chat_header_row.addLayout(header_text)
        chat_header_row.addStretch()
        chat_layout.addWidget(chat_header)

        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        chat_layout.addWidget(self.chat_display, stretch=1)

        self.voice_panel = QWidget()
        voice_layout = QVBoxLayout(self.voice_panel)
        self.voice_status = QLabel("待命 · Ready")
        self.voice_status.setObjectName("voiceStatus")
        self.voice_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.voice_status.setFont(pick_ui_font(12, bold=True))
        voice_layout.addWidget(self.voice_status)

        self.waveform = WaveformWidget()
        voice_layout.addWidget(self.waveform)

        self.big_mic_btn = QPushButton("🎤  按住说话 · Hold to Talk")
        self.big_mic_btn.setObjectName("bigMicBtn")
        self.big_mic_btn.setMinimumHeight(56)
        self.big_mic_btn.setFont(pick_ui_font(13, bold=True))
        self.big_mic_btn.pressed.connect(self._on_mic_pressed)
        self.big_mic_btn.released.connect(self._on_mic_released)
        voice_layout.addWidget(self.big_mic_btn)
        self.voice_panel.hide()
        chat_layout.addWidget(self.voice_panel)

        self.typing_bar = QWidget()
        self.typing_bar.setObjectName("typingBar")
        self.typing_bar.setFixedHeight(36)
        typing_row = QHBoxLayout(self.typing_bar)
        typing_row.setContentsMargins(12, 4, 12, 4)
        self.typing_label = QLabel(f"{COMPANION_NAME} 正在落笔…")
        self.typing_label.setObjectName("typingLabel")
        typing_row.addWidget(self.typing_label)
        self.typing_bar.hide()
        chat_layout.addWidget(self.typing_bar)

        self.text_input_row = QWidget()
        input_row = QHBoxLayout(self.text_input_row)
        input_row.setContentsMargins(0, 0, 0, 0)

        self.mic_btn = QPushButton("🎤")
        self.mic_btn.setObjectName("micBtn")
        self.mic_btn.setFixedSize(44, 44)
        self.mic_btn.setToolTip("按住说话 · Hold to talk")
        self.mic_btn.pressed.connect(self._on_mic_pressed)
        self.mic_btn.released.connect(self._on_mic_released)
        input_row.addWidget(self.mic_btn)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("写下一句… Write a message…")
        self.input_field.returnPressed.connect(self._send_message)
        input_row.addWidget(self.input_field)

        send_btn = QPushButton("寄语 · Send")
        send_btn.clicked.connect(self._send_message)
        input_row.addWidget(send_btn)
        chat_layout.addWidget(self.text_input_row)

        splitter.addWidget(chat_panel)

        status_panel = QWidget()
        status_panel.setObjectName("statusPanel")
        status_layout = QVBoxLayout(status_panel)
        rel_title = QLabel("▸ 情谊 · Bond")
        rel_title.setObjectName("sectionTitle")
        rel_title.setFont(pick_ui_font(11, bold=True))
        status_layout.addWidget(rel_title)

        self.stage_label = QLabel("缘分：—")
        self.affection_label = QLabel("情意：—")
        self.trust_label = QLabel("信任：—")
        self.familiarity_label = QLabel("熟稔：—")
        self.mood_label = QLabel("心绪：—")
        self.emotion_label = QLabel("你的心情：—")

        for lbl in (
            self.stage_label,
            self.affection_label,
            self.trust_label,
            self.familiarity_label,
            self.mood_label,
            self.emotion_label,
        ):
            lbl.setObjectName("relValue")
            lbl.setFont(pick_ui_font(10))
            status_layout.addWidget(lbl)

        status_layout.addSpacing(12)
        set_title = QLabel("▸ 设置 · Settings")
        set_title.setObjectName("sectionTitle")
        set_title.setFont(pick_ui_font(11, bold=True))
        status_layout.addWidget(set_title)

        self.tts_toggle = QCheckBox("配音 · Voice (TTS)")
        self.tts_toggle.setChecked(True)
        self.tts_toggle.toggled.connect(self._on_tts_toggled)
        status_layout.addWidget(self.tts_toggle)

        self.voice_mode_toggle = QCheckBox("语音闲谈 · Hands-free")
        self.voice_mode_toggle.toggled.connect(self._on_voice_mode_toggled)
        status_layout.addWidget(self.voice_mode_toggle)

        self.proactive_toggle = QCheckBox("主动问候 · Proactive")
        self.proactive_toggle.setChecked(True)
        status_layout.addWidget(self.proactive_toggle)

        status_layout.addStretch()
        footer = QLabel("朱砂 · 墨韵 · 金辉")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setFont(pick_ui_font(8))
        status_layout.addWidget(footer)
        splitter.addWidget(status_panel)

        splitter.setSizes([230, 640, 220])
        body_layout.addWidget(splitter)
        root.addWidget(body, stretch=1)

    def _apply_styles(self):
        self.setStyleSheet(stylesheet())
        self.setFont(pick_ui_font(10))

    def _setup_logging(self):
        log_dir = ROOT / "data"
        log_dir.mkdir(exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(name)s %(levelname)s %(message)s",
            handlers=[
                logging.FileHandler(log_dir / "voice.log", encoding="utf-8"),
            ],
            force=True,
        )

    def _on_tts_toggled(self, checked: bool):
        self.tts.enabled = checked

    def _on_voice_mode_toggled(self, checked: bool):
        if checked:
            self.tts_toggle.setChecked(True)
            self.text_input_row.hide()
            self.voice_panel.show()
            self.big_mic_btn.setText("🎤  语音闲谈开启 · Voice Mode Active")
            self.big_mic_btn.setEnabled(False)
            self.voice.start_voice_mode()
            self._append_system("语音模式已开 — 自然说话即可。月华正听着。")
        else:
            self.voice.stop_voice_mode()
            self.voice_panel.hide()
            self.text_input_row.show()
            self.big_mic_btn.setEnabled(True)
            self._append_system("语音模式已关 — 回到文字闲谈。")

    def _on_mic_pressed(self):
        if self.voice_mode_toggle.isChecked():
            return
        if self.tts.is_speaking:
            self.tts.stop()
        self.voice.start_ptt()
        self.mic_btn.setStyleSheet(
            f"background-color: {COLORS['vermillion_deep']}; border-radius: 22px;"
        )

    def _on_mic_released(self):
        if self.voice_mode_toggle.isChecked():
            return
        self.mic_btn.setStyleSheet("")
        self.voice.stop_ptt()

    def _on_voice_state(self, state: str):
        label = STATE_LABELS.get(state, state)
        self.voice_status.setText(label)
        if state == "recording":
            self.voice_status.setStyleSheet(f"color: {COLORS['vermillion_hot']};")
        elif state == "listening":
            self.voice_status.setStyleSheet(f"color: {COLORS['jade']};")
        elif state == "speaking":
            self.voice_status.setStyleSheet(f"color: {COLORS['gold_soft']};")
        else:
            self.voice_status.setStyleSheet(f"color: {COLORS['gold_soft']};")

    def _on_voice_level(self, level: float):
        self.waveform.set_level(level)
        if level > 0.25 and self.tts.is_speaking:
            self.tts.stop()
        if self.voice.voice_mode and self.voice.state == "listening":
            if level < 0.004:
                self._low_level_ticks += 1
                if self._low_level_ticks == 40:
                    self.voice_status.setText("麦克风偏弱 — 靠近一些 / 检查系统音量")
            else:
                self._low_level_ticks = 0

    def _on_voice_transcribed(self, text: str):
        if not self._send_message(text):
            self.voice.on_luna_done()

    def _on_voice_status(self, msg: str):
        self.voice_status.setText(msg)

    def _on_voice_error(self, msg: str):
        self.voice_status.setText(msg[:80])
        if "No speech" not in msg and "too short" not in msg.lower():
            QMessageBox.warning(self, "语音 · Voice Error", msg)

    def _on_luna_speaking(self):
        self.voice.on_luna_speaking()

    def _on_luna_done(self):
        self.voice.on_luna_done()

    def _show_typing(self):
        self._is_waiting = True
        self._typing_active = True
        self._typing_dots = 0
        self.typing_bar.show()
        self._render_typing()
        self._insert_typing_in_chat()
        self.typing_timer.start(400)

    def _render_typing(self):
        dots = "。" * ((self._typing_dots % 3) + 1)
        self.typing_label.setText(f"{COMPANION_NAME} 正在落笔{dots}")

    def _insert_typing_in_chat(self):
        self._remove_typing_from_chat()
        cursor = self.chat_display.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._typing_start_pos = cursor.position()
        dots = "。" * ((self._typing_dots % 3) + 1)
        self.chat_display.append(
            f'<p style="color:{COLORS["gold_soft"]};font-style:italic;margin:6px 0;">'
            f"{COMPANION_NAME} 正在落笔{dots}"
            "</p>"
        )
        self._scroll_chat_to_bottom()

    def _remove_typing_from_chat(self):
        if self._typing_start_pos is None:
            return
        cursor = self.chat_display.textCursor()
        cursor.setPosition(self._typing_start_pos)
        cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self._typing_start_pos = None

    def _scroll_chat_to_bottom(self):
        bar = self.chat_display.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _animate_typing(self):
        if not self._typing_active:
            return
        self._typing_dots += 1
        self._render_typing()
        self._insert_typing_in_chat()

    def _hide_typing(self):
        self._is_waiting = False
        self._typing_active = False
        self.typing_timer.stop()
        self.typing_bar.hide()
        self.typing_label.setText("")
        self._remove_typing_from_chat()

    def _run_worker(self, method: str, path: str, on_success, json_data: dict | None = None):
        worker = ApiWorker(method, path, json_data)
        worker.finished.connect(on_success)
        worker.error.connect(self._on_error)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.error.connect(lambda: self._cleanup_worker(worker))
        self.workers.append(worker)
        worker.start()

    def _cleanup_worker(self, worker: ApiWorker):
        if worker in self.workers:
            self.workers.remove(worker)

    def _check_backend(self):
        self._run_worker("GET", "/health", self._on_backend_ok)

    def _on_backend_ok(self, _data):
        self._load_conversations()
        self.proactive_timer.start(PROACTIVE_INTERVAL_MS)
        QTimer.singleShot(3000, self._check_proactive)

    def _check_proactive(self):
        if not self.proactive_toggle.isChecked() or self.conversation_id is None:
            return
        if self._is_waiting or self.voice_mode_toggle.isChecked():
            return
        worker = ApiWorker("POST", f"/conversations/{self.conversation_id}/proactive")
        worker.finished.connect(self._on_proactive_response)
        worker.error.connect(lambda _: None)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.error.connect(lambda: self._cleanup_worker(worker))
        self.workers.append(worker)
        worker.start()

    def _on_proactive_response(self, data: dict):
        if not data.get("sent"):
            return
        msg = data["message"]
        self._append_message("assistant", msg["content"], msg.get("emotion"), proactive=True)
        self.tts.speak(msg["content"])
        if data.get("relationship"):
            self._update_relationship(data["relationship"])

    def _on_error(self, msg: str):
        self._hide_typing()
        self.input_field.setEnabled(True)
        self.voice.on_luna_done()

        if "Connect" in msg or "refused" in msg.lower():
            QMessageBox.critical(
                self,
                "后端未开 · Backend Offline",
                "请先启动后端：\n  python run_backend.py",
            )
        elif "quota" in msg.lower() or "429" in msg:
            QMessageBox.critical(self, "额度不足 · Quota", f"{msg}\n\nCheck aistudio.google.com")
        elif "api key" in msg.lower() or "401" in msg:
            QMessageBox.critical(self, "密钥错误 · API Key", f"{msg}\n\nCheck .env")
        elif "not_due" not in msg:
            QMessageBox.warning(self, "提示 · Notice", msg)

    def _load_conversations(self):
        self._run_worker("GET", "/conversations", self._on_conversations_loaded)

    def _on_conversations_loaded(self, data: list):
        self.conv_list.clear()
        for conv in data:
            item = QListWidgetItem(conv["title"])
            item.setData(Qt.ItemDataRole.UserRole, conv["id"])
            self.conv_list.addItem(item)

        if data and self.conversation_id is None:
            self.conversation_id = data[0]["id"]
            self.conv_list.setCurrentRow(0)
            self._load_messages()
            self._load_relationship()
        elif not data:
            self._create_conversation()

    def _create_conversation(self):
        self._run_worker("POST", "/conversations", self._on_conversation_created)

    def _on_conversation_created(self, conv: dict):
        self.conversation_id = conv["id"]
        self._load_conversations()
        self.chat_display.clear()
        self._append_system(f"新会话已开。向{COMPANION_NAME}打个招呼吧。")
        self._load_relationship()

    def _on_conv_selected(self, item: QListWidgetItem):
        self.conversation_id = item.data(Qt.ItemDataRole.UserRole)
        self._load_messages()
        self._load_relationship()

    def _load_messages(self):
        if self.conversation_id is None:
            return
        self._run_worker(
            "GET",
            f"/conversations/{self.conversation_id}/messages",
            self._on_messages_loaded,
        )

    def _on_messages_loaded(self, messages: list):
        self.chat_display.clear()
        if not messages:
            self._append_system("尚无消息。写下一句吧。")
            return
        for msg in messages:
            self._append_message(msg["role"], msg["content"], msg.get("emotion"))

    def _load_relationship(self):
        if self.conversation_id is None:
            return
        self._run_worker(
            "GET",
            f"/conversations/{self.conversation_id}/relationship",
            self._on_relationship_loaded,
        )

    def _update_relationship(self, rel: dict):
        stage_key = rel["stage"]
        stage_cn = STAGE_CN.get(stage_key, stage_key)
        self.stage_label.setText(f"缘分：{stage_cn} · {stage_key.replace('_', ' ').title()}")
        self.affection_label.setText(f"情意：{rel['affection']:.0%}")
        self.trust_label.setText(f"信任：{rel['trust']:.0%}")
        self.familiarity_label.setText(f"熟稔：{rel['familiarity']:.0%}")
        self.mood_label.setText(f"心绪：{rel['mood'].title()}")

    def _on_relationship_loaded(self, rel: dict):
        self._update_relationship(rel)

    def _send_message(self, text: str | None = None) -> bool:
        if text is None:
            text = self.input_field.text().strip()
        if not text or self.conversation_id is None or self._is_waiting:
            if text and self.conversation_id is None:
                self.voice.status_message.emit("请先选择会话")
            elif text and self._is_waiting:
                self.voice.status_message.emit(f"{COMPANION_NAME} 还在写上一句…")
            return False

        self.input_field.clear()
        self.input_field.setEnabled(False)
        self._append_message("user", text)
        self._show_typing()
        self.voice.on_response_waiting()

        self._run_worker(
            "POST",
            f"/conversations/{self.conversation_id}/chat",
            self._on_chat_response,
            {"message": text},
        )
        return True

    def _on_chat_response(self, data: dict):
        self._hide_typing()
        self.input_field.setEnabled(True)
        assistant = data["assistant_message"]
        content = assistant["content"]
        self._append_message("assistant", content, assistant.get("emotion"))
        if content.strip() and self.tts.enabled:
            self.tts.speak(content)
        elif self.voice.voice_mode:
            self.voice.on_luna_done()

        self._update_relationship(data["relationship"])
        self.emotion_label.setText(
            f"你的心情：{data['detected_emotion'].title()} "
            f"({data['intensity']:.0%})"
        )

    def _append_system(self, text: str):
        self.chat_display.append(
            f'<p style="color:{COLORS["muted"]};"><i>— {text} —</i></p>'
        )
        self._scroll_chat_to_bottom()

    def _append_message(
        self,
        role: str,
        text: str,
        emotion: str | None = None,
        proactive: bool = False,
    ):
        if role == "user":
            color = COLORS["user"]
            name = "你 · You"
            avatar_html = ""
        else:
            color = COLORS["vermillion"]
            name = COMPANION_NAME
            if avatar_exists():
                src = avatar_file_url(48)
                avatar_html = (
                    f'<img src="{src}" width="28" height="28" '
                    f'style="vertical-align:middle;margin-right:6px;"/>'
                )
            else:
                avatar_html = ""
        emo = (
            f' <span style="color:{COLORS["muted"]};font-size:11px;">({emotion})</span>'
            if emotion
            else ""
        )
        badge = (
            f' <span style="color:{COLORS["gold"]};font-size:10px;">[主动问候]</span>'
            if proactive
            else ""
        )
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.chat_display.append(
            f'<p style="margin:8px 0;">'
            f'{avatar_html}<b style="color:{color};">{name}{emo}{badge}</b><br/>'
            f'<span style="color:{COLORS["cream"]};">{safe}</span></p>'
        )
        self._scroll_chat_to_bottom()

    def closeEvent(self, event):
        self.voice.stop_voice_mode()
        self.tts.stop()
        super().closeEvent(event)


def main():
    from desktop.avatar import AVATAR_PATH

    app = QApplication(sys.argv)
    app.setFont(pick_ui_font(10))
    if AVATAR_PATH.is_file():
        app.setWindowIcon(QIcon(str(AVATAR_PATH)))
    window = ChatWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
