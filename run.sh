#!/usr/bin/env bash
# Smart Irrigation Dashboard Launcher
cd "$(dirname "$0")"

echo "=================================================="
echo "🌱 Starting Smart Irrigation PC Dashboard"
echo "🌐 URL: http://127.0.0.1:5050"
echo "=================================================="

exec python3 app.py

