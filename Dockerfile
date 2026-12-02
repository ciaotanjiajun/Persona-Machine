# persona-machine（机器）—— Linux 容器化
#
# 构建：
#   docker build -t persona-machine .
#
# 跑（一个人格一个容器）：
#   docker run -d --name persona-machine \
#     -p 8080:8080 -p 8100:8100 \
#     -v $PWD/数据:/app/数据 \
#     -v $PWD/媒体:/app/媒体 \
#     -v $PWD/日志:/app/日志 \
#     persona-machine --人格 伊蕾娜
#
# 也可以用 docker-compose.yml（见同目录）。
FROM python:3.12-slim

# 系统依赖（ffmpeg 是媒体编解码，要的话自己加）
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖（层缓存：改代码不动这层）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 再拷代码
COPY . .

# 数据 / 媒体 / 日志 卷：跨容器持久化
VOLUME ["/app/数据", "/app/媒体", "/app/日志"]

# OneBot 8080 / 控制台 8100
EXPOSE 8080 8100

# 启动：跟 启动.sh 一致（systemctl 在容器里没用，直接跑入口）
ENTRYPOINT ["python3", "启动入口.py"]
CMD ["--人格", "伊蕾娜"]
