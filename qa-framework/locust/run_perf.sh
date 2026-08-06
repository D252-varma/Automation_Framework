#!/bin/bash
# Enterprise QA Automation Framework - Locust Performance Test Runner
# Allows running different types of performance tests by specifying the profile.

# Exit immediately if a command exits with a non-zero status
set -e

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
cd "$SCRIPT_DIR/.."

# Default values
PROFILE=${1:-"smoke"}
HOST=${2:-"https://jsonplaceholder.typicode.com"}
LOCUST_FILE="locust/locustfile.py"

echo "================================================================="
echo "Starting Locust Performance Test with Profile: '$PROFILE'"
echo "Target Host: $HOST"
echo "================================================================="

case "$PROFILE" in
    "smoke")
        echo "Running Smoke Load Test (1 User, Hatch Rate 1/sec, 1m duration)..."
        .venv/bin/locust -f "$LOCUST_FILE" --headless -u 1 -r 1 --run-time 1m --host "$HOST" --html reports/performance_smoke_report.html
        ;;
    "load")
        echo "Running Standard Load Test (50 Users, Hatch Rate 2/sec, 5m duration)..."
        .venv/bin/locust -f "$LOCUST_FILE" --headless -u 50 -r 2 --run-time 5m --host "$HOST" --html reports/performance_load_report.html
        ;;
    "stress")
        echo "Running Stress Test (200 Users, Hatch Rate 10/sec, 5m duration)..."
        .venv/bin/locust -f "$LOCUST_FILE" --headless -u 200 -r 10 --run-time 5m --host "$HOST" --html reports/performance_stress_report.html
        ;;
    "spike")
        echo "Running Spike Test (500 Users, Hatch Rate 50/sec, 2m duration)..."
        .venv/bin/locust -f "$LOCUST_FILE" --headless -u 500 -r 50 --run-time 2m --host "$HOST" --html reports/performance_spike_report.html
        ;;
    "peak")
        echo "Running Peak Load Test (150 Users, Hatch Rate 5/sec, 10m duration)..."
        .venv/bin/locust -f "$LOCUST_FILE" --headless -u 150 -r 5 --run-time 10m --host "$HOST" --html reports/performance_peak_report.html
        ;;
    "ui")
        echo "Running Web Interface (starts Locust interactive web portal)..."
        echo "Navigate to http://localhost:8089 to control the test run."
        .venv/bin/locust -f "$LOCUST_FILE" --host "$HOST"
        ;;
    *)
        echo "Unknown profile: '$PROFILE'"
        echo "Available profiles: smoke, load, stress, spike, peak, ui"
        exit 1
        ;;
esac

echo "================================================================="
echo "Locust Performance Test completed successfully."
echo "================================================================="
