from __future__ import annotations

import logging
from functools import partial

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .backup import BackupFormatError, BackupService, RestoreResult
from .models import AppSettings, CollapseStrategy, DockSide, ThemeMode
from .platform import set_autostart
from .repositories import SettingsRepository


class SettingsDialog(QDialog):
    settings_applied = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        settings: AppSettings,
        settings_repo: SettingsRepository,
        backup: BackupService,
        hotkey_status: str,
        applied_strategy: CollapseStrategy,
        parent=None,
    ):
        super().__init__(parent)
        self.settings = settings
        self.repo = settings_repo
        self.backup = backup
        self.setWindowTitle("PeekMemo 설정")
        self.setMinimumWidth(430)
        outer = QVBoxLayout(self)
        form = QFormLayout()
        self.side = QComboBox()
        self.side.addItem("오른쪽", DockSide.RIGHT.value)
        self.side.addItem("왼쪽", DockSide.LEFT.value)
        self.side.setCurrentIndex(self.side.findData(settings.dock_side.value))
        self.strategy = QComboBox()
        self.strategy.addItem("자동", CollapseStrategy.AUTO.value)
        self.strategy.addItem("위치 이동", CollapseStrategy.MOVE.value)
        self.strategy.addItem("창 크기 변경", CollapseStrategy.RESIZE.value)
        self.strategy.setCurrentIndex(self.strategy.findData(settings.collapse_strategy.value))
        self.reveal = QSpinBox()
        self.reveal.setRange(10, 50)
        self.reveal.setValue(settings.reveal_width)
        self.reveal.setSuffix(" px")
        self.width = QSpinBox()
        self.width.setRange(260, 600)
        self.width.setValue(settings.panel_width)
        self.width.setSuffix(" px")
        self.height = QSpinBox()
        self.height.setRange(320, 900)
        self.height.setValue(settings.panel_height)
        self.height.setSuffix(" px")
        self.delay = QSpinBox()
        self.delay.setRange(100, 5000)
        self.delay.setValue(settings.hide_delay_ms)
        self.delay.setSuffix(" ms")
        self.animation = QSpinBox()
        self.animation.setRange(0, 1000)
        self.animation.setValue(settings.animation_ms)
        self.animation.setSuffix(" ms")
        self.opacity = QSpinBox()
        self.opacity.setRange(40, 100)
        self.opacity.setValue(settings.opacity)
        self.opacity.setSuffix(" %")
        self.theme = QComboBox()
        self.theme.addItem("시스템", ThemeMode.SYSTEM.value)
        self.theme.addItem("라이트", ThemeMode.LIGHT.value)
        self.theme.addItem("다크", ThemeMode.DARK.value)
        self.theme.setCurrentIndex(self.theme.findData(settings.theme.value))
        self.auto_hide = QCheckBox("사용")
        self.auto_hide.setChecked(settings.auto_hide)
        self.always_top = QCheckBox("사용")
        self.always_top.setChecked(settings.always_on_top)
        self.open_last = QCheckBox("사용")
        self.open_last.setChecked(settings.open_last_note)
        self.autostart = QCheckBox("Linux 로그인 시 시작")
        self.autostart.setChecked(settings.autostart)
        rows = (
            ("도킹 방향", self.side),
            ("접기 방식", self.strategy),
            ("노출 폭 (10–50)", self.reveal),
            ("패널 너비 (260–600)", self.width),
            ("패널 높이 (320–900)", self.height),
            ("자동 숨김 지연 (100–5000)", self.delay),
            ("애니메이션 (0–1000)", self.animation),
            ("불투명도 (40–100)", self.opacity),
            ("테마", self.theme),
            ("자동 숨김", self.auto_hide),
            ("항상 위", self.always_top),
            ("마지막 메모 열기", self.open_last),
            ("자동 실행", self.autostart),
        )
        for label, widget in rows:
            widget.setAccessibleName(label)
            form.addRow(label, widget)
        for (_, first), (_, second) in zip(rows, rows[1:]):
            QWidget.setTabOrder(first, second)
        outer.addLayout(form)
        self.applied_label = QLabel(
            "현재 적용 방식: "
            + ("위치 이동" if applied_strategy == CollapseStrategy.MOVE else "창 크기 변경")
        )
        self.applied_label.setObjectName("muted")
        outer.addWidget(self.applied_label)
        self.hotkey_label = QLabel("전역 단축키 Ctrl+Alt+M: " + (hotkey_status or "확인 중"))
        self.hotkey_label.setWordWrap(True)
        self.hotkey_label.setObjectName("muted")
        outer.addWidget(self.hotkey_label)
        self.autostart_status = QLabel()
        self.autostart_status.setWordWrap(True)
        self.autostart_status.setObjectName("muted")
        self.autostart_status.hide()
        outer.addWidget(self.autostart_status)
        files = QHBoxLayout()
        export = QPushButton("백업 내보내기")
        restore = QPushButton("백업 복원")
        merge = QPushButton("백업 병합")
        export.setAccessibleName("JSON 백업 내보내기")
        restore.setAccessibleName("JSON 백업 덮어쓰기 복원")
        merge.setAccessibleName("JSON 백업 UUID 병합")
        files.addWidget(export)
        files.addWidget(restore)
        files.addWidget(merge)
        outer.addLayout(files)
        self.backup_status = QLabel("백업 작업 결과가 여기에 표시됩니다.")
        self.backup_status.setWordWrap(True)
        self.backup_status.setObjectName("muted")
        self.backup_status.setAccessibleName("최근 백업 작업 결과")
        outer.addWidget(self.backup_status)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        quit_button = QPushButton("앱 종료")
        quit_button.setAccessibleName("PeekMemo 완전히 종료")
        buttons.addButton(quit_button, QDialogButtonBox.ButtonRole.DestructiveRole)
        outer.addWidget(buttons)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        quit_button.clicked.connect(self.quit_requested)
        export.clicked.connect(self._export)
        restore.clicked.connect(partial(self._restore, "overwrite"))
        merge.clicked.connect(partial(self._restore, "merge"))

    def apply(self) -> None:
        old_autostart = self.settings.autostart
        self.settings.dock_side = DockSide(self.side.currentData())
        self.settings.collapse_strategy = CollapseStrategy(self.strategy.currentData())
        self.settings.reveal_width = self.reveal.value()
        self.settings.panel_width = self.width.value()
        self.settings.panel_height = self.height.value()
        self.settings.hide_delay_ms = self.delay.value()
        self.settings.animation_ms = self.animation.value()
        self.settings.opacity = self.opacity.value()
        self.settings.theme = ThemeMode(self.theme.currentData())
        self.settings.auto_hide = self.auto_hide.isChecked()
        self.settings.always_on_top = self.always_top.isChecked()
        self.settings.open_last_note = self.open_last.isChecked()
        self.settings.autostart = self.autostart.isChecked()
        if old_autostart != self.settings.autostart:
            try:
                set_autostart(self.settings.autostart)
                self.autostart_status.setText("자동 실행 설정을 적용했습니다.")
                self.autostart_status.show()
            except OSError as exc:
                self.settings.autostart = old_autostart
                self.autostart.setChecked(old_autostart)
                self.autostart_status.setText(f"자동 실행 실패: {exc}")
                self.autostart_status.show()
                logging.getLogger(__name__).warning("Autostart update failed: %s", exc)
                QMessageBox.warning(self, "자동 실행 실패", str(exc))
        try:
            self.repo.save(self.settings)
        except Exception as exc:
            logging.getLogger(__name__).exception("Failed to save settings")
            QMessageBox.warning(self, "설정 저장 실패", str(exc))
            return
        self.settings_applied.emit()
        self.accept()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "백업 저장", "peekmemo-backup.json", "JSON (*.json)"
        )
        if path:
            try:
                self.backup.export_file(path)
                self.backup_status.setText(f"백업 완료: {path}")
                QMessageBox.information(self, "백업 완료", "백업 파일을 저장했습니다.")
            except (OSError, ValueError, BackupFormatError) as exc:
                logging.getLogger(__name__).exception("Backup export failed")
                self.backup_status.setText(f"백업 실패: {exc}")
                QMessageBox.warning(self, "백업 실패", str(exc))

    def _restore(self, mode: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "백업 선택", "", "JSON (*.json)")
        if not path:
            return
        prompt = (
            "현재 메모와 설정을 백업으로 교체합니다. 복원 직전 DB 안전 사본을 만듭니다."
            if mode == "overwrite"
            else "같은 UUID 메모를 교체하고 현재 전용 메모와 설정은 유지합니다."
        )
        if QMessageBox.question(self, "복원 확인", prompt) != QMessageBox.StandardButton.Yes:
            return
        try:
            result = self.backup.import_file(path, mode)
            self._show_restore_result(result)
            self.settings_applied.emit()
            QMessageBox.information(self, "복원 완료", self.backup_status.text())
        except (OSError, ValueError, BackupFormatError) as exc:
            logging.getLogger(__name__).exception("Backup restore failed")
            self.backup_status.setText(f"복원 실패: {exc}")
            QMessageBox.warning(self, "복원 실패", str(exc))

    def _show_restore_result(self, result: RestoreResult) -> None:
        safety = str(result.safety_backup) if result.safety_backup else "없음"
        self.backup_status.setText(
            f"복원 완료 · 추가 {result.inserted} · 교체 {result.updated} · 유지 {result.preserved}"
            f" · 안전 사본: {safety}"
        )
