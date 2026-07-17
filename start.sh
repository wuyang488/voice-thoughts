#!/bin/bash

# 语音想法 - 启动脚本
# 用法: ./start.sh

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$PROJECT_DIR/server.log"
PID_FILE="$PROJECT_DIR/server.pid"

case "${1:-start}" in
  start)
    if [ -f "$PID_FILE" ] && kill -0 $(cat "$PID_FILE") 2>/dev/null; then
      echo "服务已在运行中 (PID: $(cat $PID_FILE))"
      exit 0
    fi
    echo "启动语音想法服务..."
    nohup /Users/yang/.workbuddy/binaries/python/envs/vt2/bin/python "$PROJECT_DIR/backend/main.py" > "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 2
    LOCAL_IP=$(ipconfig getifaddr en0 2>/dev/null || ifconfig | grep "inet " | grep -v 127.0.0.1 | awk '{print $2}' | head -1)
    echo "✅ 服务已启动！"
    echo "   本机访问: http://localhost:8177"
    echo "   手机访问: http://$LOCAL_IP:8177"
    echo "   日志: $LOG_FILE"
    ;;
  stop)
    if [ -f "$PID_FILE" ] && kill -0 $(cat "$PID_FILE") 2>/dev/null; then
      kill $(cat "$PID_FILE") && rm -f "$PID_FILE"
      echo "✅ 服务已停止"
    else
      echo "服务未运行"
    fi
    ;;
  restart)
    $0 stop; sleep 1; $0 start
    ;;
  status)
    if [ -f "$PID_FILE" ] && kill -0 $(cat "$PID_FILE") 2>/dev/null; then
      echo "✅ 服务运行中 (PID: $(cat $PID_FILE))"
    else
      echo "❌ 服务未运行"
    fi
    ;;
  *)
    echo "用法: $0 {start|stop|restart|status}"
    ;;
esac
