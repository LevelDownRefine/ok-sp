"""Independent Qt test window; contains no game assets or game connection."""
import argparse
import csv
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace


def build_window():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QWidget, QLabel, QPushButton

    window = QWidget()
    width, height = 960, 540
    window.setWindowTitle('OK-SP synthetic sign-in window (not a game)')
    window.setFixedSize(width, height)
    window.setFont(QFont('DejaVu Sans', 11))
    window.setStyleSheet('QWidget {background: #283038; color: white} QPushButton {border: 0}')

    def put(widget, x, y, w=92, h=28):
        widget.setGeometry(round(x*width-w/2), round(y*height-h/2), w, h)
        if isinstance(widget, QLabel):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return widget

    put(QLabel('City Events', window), .08, .064, 130)
    put(QLabel('Opening Sign In', window), .10, .30, 154)
    put(QLabel('Opening Sign In', window), .905, .18, 160)
    put(QLabel('SYNTHETIC FIXTURE', window), .13, .50, 180)
    banner = put(QLabel('No rewards sent to any account', window), .55, .37, 300)

    def claim():
        buttons[0].setEnabled(False)
        buttons[0].setText('Signed')
        banner.setText('Items Obtained')

    buttons = []
    for i in range(7):
        x = .324+i*.1006
        put(QLabel(f'Day {i+1:02d}', window), x, .564)
        button = put(QPushButton('Claim' if not i else 'Sign In', window), x, .876)
        button.setEnabled(i == 0)
        buttons.append(button)
    buttons[0].clicked.connect(claim)

    def dismiss():
        if not buttons[0].isEnabled():
            banner.setText('Mock reward acknowledged')

    close = put(QPushButton('Dismiss mock reward', window), .5, .96, 200)
    close.clicked.connect(dismiss)
    return window, banner, buttons, close


def read_with_tesseract(binary, picture):
    """Smoke-test adapter only; production continues to use the OK OCR engine."""
    tsv = subprocess.run([binary, str(picture), 'stdout', '--psm', '11', 'tsv'],
                         text=True, capture_output=True, check=True, timeout=12).stdout
    lines = {}
    for token in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
        if token['text'].strip():
            lines.setdefault(tuple(token[k] for k in ('block_num', 'par_num', 'line_num')), []).append(token)
    for row in lines.values():
        x = min(int(t['left']) for t in row)
        y = min(int(t['top']) for t in row)
        right = max(int(t['left'])+int(t['width']) for t in row)
        bottom = max(int(t['top'])+int(t['height']) for t in row)
        yield SimpleNamespace(name=' '.join(t['text'] for t in row),
                              x=x, y=y, width=right-x, height=bottom-y)


def assert_pixels(window, folder, binary, expected):
    from src.daily import observe

    picture = Path(folder) / 'window.png'
    assert window.grab().save(str(picture))
    result = observe(list(read_with_tesseract(binary, picture)), 960, 540)
    if expected:
        assert result.page == '开幕签到' and result.items[0].state == expected, result.report()
    else:
        assert result.page == '未知', result.report()


def main():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--with-ocr', action='store_true')
    args = parser.parse_args()
    app = QApplication([])
    window, banner, buttons, close = build_window()
    window.show()
    if not args.smoke:
        return app.exec()
    binary = shutil.which('tesseract') if args.with_ocr else None
    if args.with_ocr and not binary:
        parser.error('--with-ocr requires tesseract')
    app.processEvents()
    assert window.isVisible() and not window.grab().isNull()
    assert sum(b.isEnabled() for b in buttons) == 1
    with tempfile.TemporaryDirectory() as folder:
        if binary:
            assert_pixels(window, folder, binary, '待领取')
        QTest.mouseClick(buttons[1], Qt.MouseButton.LeftButton)
        assert buttons[0].text() == 'Claim' and banner.text() == 'No rewards sent to any account'
        QTest.mouseClick(buttons[0], Qt.MouseButton.LeftButton)
        assert not buttons[0].isEnabled() and banner.text() == 'Items Obtained'
        if binary:
            assert_pixels(window, folder, binary, None)
        QTest.mouseClick(close, Qt.MouseButton.LeftButton)
        assert banner.text() == 'Mock reward acknowledged'
        assert not window.grab().isNull()
        if binary:
            assert_pixels(window, folder, binary, '未知')
    status = ', actual window pixels through Tesseract' if binary else ''
    print('PASS synthetic Qt window: locked cell, mock claim, mock overlay, dismiss' + status)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
