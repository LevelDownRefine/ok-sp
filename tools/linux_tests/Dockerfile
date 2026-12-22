# WSL/Linux 离线测试镜像，由 run.sh 构建和调用。只跑离线合成测试，不能连接游戏、截图或输入。
FROM python:3.12-slim AS base
COPY requirements.txt /tmp/
# requirements.txt 的哈希只含 Windows wheel，这里只取版本约束。
RUN grep -E '^[a-zA-Z]' /tmp/requirements.txt | awk '{print $1}' | sed 's/\[.*\]//' > /tmp/pins.txt \
 && grep -vE '^(pywin32|comtypes|mouse|pycaw|pydirectinput|pynput|pyappify|openvino-minimal|ok-.*)==' /tmp/pins.txt > /tmp/linux.txt \
 && grep -E '^pynput==' /tmp/pins.txt > /tmp/pynput.txt

FROM base AS plain
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -c /tmp/linux.txt numpy opencv-python-headless==5.1.0.95

FROM base AS full
RUN python -m venv /venv-ok \
 && /venv-ok/bin/pip install --no-cache-dir -r /tmp/linux.txt opencv-python-headless==5.1.0.95 PySide6==6.12.0
# pynput 依赖的 evdev 只有源码包，测试不需要；ok-script 的 Windows 依赖同样不装。
RUN /venv-ok/bin/pip install --no-cache-dir --no-deps -r /tmp/pynput.txt "$(grep '^ok-script==' /tmp/pins.txt)"

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git libgl1 libegl1 libglib2.0-0 \
    libxkbcommon0 libdbus-1-3 libfontconfig1 fonts-noto-cjk && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'
COPY --from=plain /venv /venv
COPY --from=full /venv-ok /venv-ok
ENV PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen HOME=/tmp
