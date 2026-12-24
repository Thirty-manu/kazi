#!/usr/bin/env bash
# bash kazi.sh start | share | stop | status | test
# "share" also lets phones and tablets on the same Wi-Fi in
cd "$(dirname "$0")" || exit 1
port="${KAZI_PORT:-5050}"

running() { [ -f kazi.pid ] && kill -0 "$(cat kazi.pid)" 2>/dev/null; }
answers() { venv/bin/python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:$port/static/icon.svg', timeout=2)" 2>/dev/null; }

case "${1:-start}" in
  start|share)
    if [ "$1" = share ]; then
      export KAZI_HOST=0.0.0.0
      [ -f kazi.pid ] && bash ./kazi.sh stop
    fi
    if running; then echo "Already running at http://127.0.0.1:$port"; exit; fi
    if ! cmp -s requirements.txt venv/installed.txt; then
      echo "Setting up Python packages, this happens once..."
      python3 -m venv venv && venv/bin/pip install -q -r requirements.txt || exit 1
      cp requirements.txt venv/installed.txt
    fi
    nohup venv/bin/python run.py > kazi.log 2>&1 &
    echo $! > kazi.pid
    for _ in $(seq 20); do
      running || break
      if answers; then
        echo "Kazi is running at http://127.0.0.1:$port"
        if [ "$1" = share ]; then
          for ip in $(hostname -I 2>/dev/null); do
            case "$ip" in *:*) ;; *) echo "Other devices: http://$ip:$port" ;; esac
          done
        fi
        exit
      fi
      sleep 0.5
    done
    echo "It didn't start. Here is why:"; tail -5 kazi.log; rm -f kazi.pid; exit 1 ;;
  stop)
    if running; then kill "$(cat kazi.pid)"; echo "Stopped."; else echo "It wasn't running."; fi
    rm -f kazi.pid ;;
  status)
    if running; then echo "Running at http://127.0.0.1:$port"; else echo "Not running."; fi ;;
  test)
    venv/bin/pip install -q pytest && venv/bin/python -m pytest -q ;;
  *) echo "Use: bash kazi.sh start, share, stop, status or test" ;;
esac
