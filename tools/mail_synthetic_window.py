"""Independent mailbox mock, never attached to a game client."""
import argparse
from pathlib import Path
import shutil
import tempfile

from tools.signin_synthetic_window import read_with_tesseract


def build_window():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QLabel, QPushButton, QWidget

    window = QWidget()
    width, height = 960, 540
    window.setWindowTitle('OK-SP synthetic mailbox (not a game)')
    window.setFixedSize(width, height)
    window.setFont(QFont('DejaVu Sans', 11))
    window.setStyleSheet('QWidget {background: #283038; color: white} QPushButton {border: 0}')

    def put(widget, x, y, w=105, h=26):
        widget.setGeometry(round(x*width-w/2), round(y*height-h/2), w, h)
        if isinstance(widget, QLabel):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return widget

    put(QLabel('Mail', window), .068, .063)
    put(QLabel('SYNTHETIC FIXTURE', window), .18, .18, 190)
    put(QLabel('Attachments', window), .367, .725)
    banner = put(QLabel('Mock mail only', window), .54, .36, 240)
    one = put(QPushButton('Claim', window), .877, .91)
    all_ = put(QPushButton('Claim All', window), .197, .91)
    delete_read = put(QPushButton('Delete Read', window), .078, .91, 100)
    close = put(QPushButton('Dismiss overlay', window), .53, .91, 160)
    clear = put(QPushButton('Reset simulator', window), .80, .19, 150)
    state = {'single': 0, 'all': 0, 'delete': 0}

    def claim(all_requested=False):
        label = 'all' if all_requested else 'single'
        state[label] += 1
        one.setEnabled(False)
        one.setText('Claimed')
        if all_requested:
            all_.setEnabled(False)
            all_.setText('Finished')
        banner.setText('Items Obtained')

    def blocked_delete():
        state['delete'] += 1  # A sentinel only; there is deliberately no delete operation.

    def reset():
        one.setEnabled(True)
        all_.setEnabled(True)
        one.setText('Claim')
        all_.setText('Claim All')
        banner.setText('Mock mail only')

    one.clicked.connect(claim)
    all_.clicked.connect(lambda: claim(True))
    delete_read.clicked.connect(blocked_delete)
    close.clicked.connect(lambda: banner.setText('Mock overlay dismissed'))
    clear.clicked.connect(reset)
    return window, one, all_, close, clear, state


def inspect_pixels(window, folder, binary, *, crops=False):
    from src.daily import observe

    file = Path(folder) / 'mail.png'
    assert window.grab().save(str(file))
    if crops:
        import numpy as np
        from PIL import Image
        from src.mail import read_mail_crops

        with Image.open(file) as picture:
            frame = np.asarray(picture.convert('RGB'))

        def read(crop):
            roi = Path(folder) / 'mail_roi.png'
            Image.fromarray(crop).save(roi)
            return list(read_with_tesseract(binary, roi))

        boxes = list(read_mail_crops(frame, read))
    else:
        boxes = list(read_with_tesseract(binary, file))
    return observe(boxes, 960, 540)


def main():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--with-ocr', action='store_true')
    args = parser.parse_args()
    app = QApplication([])
    window, one, all_, close, clear, state = build_window()
    window.show()
    if not args.smoke:
        return app.exec()
    binary = shutil.which('tesseract') if args.with_ocr else None
    if args.with_ocr and not binary:
        parser.error('--with-ocr requires tesseract')
    app.processEvents()
    assert window.isVisible()
    with tempfile.TemporaryDirectory() as folder:
        if binary:
            for crops in (False, True):
                result = inspect_pixels(window, folder, binary, crops=crops)
                assert result.page == '邮件' and result.items[0].value == '单领按钮可见', result.report()
                assert result.items[1].value == '全领按钮可见' and result.items[1].state == '未知', result.report()
        QTest.mouseClick(one, Qt.MouseButton.LeftButton)
        assert state == {'single': 1, 'all': 0, 'delete': 0}
        if binary:
            assert inspect_pixels(window, folder, binary).page == '未知'
        QTest.mouseClick(close, Qt.MouseButton.LeftButton)
        if binary:
            result = inspect_pixels(window, folder, binary)
            assert result.page == '邮件' and result.items[1].value == '全领按钮可见', result.report()
            assert result.items[0].value != '单领按钮可见', result.report()
        QTest.mouseClick(clear, Qt.MouseButton.LeftButton)
        QTest.mouseClick(all_, Qt.MouseButton.LeftButton)
        assert state == {'single': 1, 'all': 1, 'delete': 0}
        QTest.mouseClick(close, Qt.MouseButton.LeftButton)
        if binary:
            assert inspect_pixels(window, folder, binary).page == '未知'
    print('PASS synthetic Qt mailbox: one/all claim modes, overlay, no delete' +
          ('; actual window pixels and production OCR crops inspected by Tesseract' if binary else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
