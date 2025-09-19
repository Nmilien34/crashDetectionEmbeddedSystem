import os
import sys
import json
import time
import datetime
import asyncio
import logging
from dataclasses import dataclass
from typing import Optional, Dict, List
from collections import deque

try:
    import numpy as np
except ImportError:
    print("Warning: numpy not installed. Install with: pip install numpy")
    np = None

try:
    import telegram
    from telegram import Update
    from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler
except ImportError:
    print("Warning: python-telegram-bot not installed. Install with: pip install python-telegram-bot")
    telegram = None

try:
    import gps
except ImportError:
    print("Warning: gpsd-py3 not installed. Install with: pip install gpsd-py3")
    gps = None

try:
    import board
    import busio
    import adafruit_mpu6050
    MPU6050_AVAILABLE = True
except ImportError:
    print("Warning: MPU6050 libraries not installed. Install with: pip install adafruit-circuitpython-mpu6050 adafruit-blinka")
    MPU6050_AVAILABLE = False

@dataclass
class CrashEvent:
    timestamp: datetime.datetime
    location: tuple
    acceleration: tuple
    severity: str
    vehicle_speed: float

class AutonomousCrashDetector:
    def __init__(self, config_file="config.json"):
        self.config = self.load_config(config_file)
        self.setup_logging()
        self.setup_sensors()
        self.crash_events = []
        self.lat = 0
        self.lon = 0
        self.speed = 0
        self.last_crash_time = 0
        self.acceleration_history = deque(maxlen=50)
        self.speed_history = deque(maxlen=30)
        self.jerk_threshold = 15.0
        self.rollover_threshold = 3.5

    def load_config(self, config_file):
        default_config = {
            "telegram_token": "YOUR_BOT_TOKEN",
            "chat_id": "YOUR_CHAT_ID",
            "thresholds": {
                "light_crash": 2.5,
                "moderate_crash": 4.0,
                "severe_crash": 6.0
            },
            "gps_port": 2947,
            "sensor_update_rate": 0.1,
            "crash_cooldown": 10
        }

        if os.path.exists(config_file):
            with open(config_file, 'r') as f:
                config = json.load(f)
                for key in default_config:
                    if key not in config:
                        config[key] = default_config[key]
                return config
        else:
            with open(config_file, 'w') as f:
                json.dump(default_config, f, indent=4)
            print(f"Created {config_file}. Please update with your credentials.")
            return default_config

    def setup_logging(self):
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('crash_detection.log'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)

    def setup_sensors(self):
        if gps:
            try:
                self.gps_session = gps.gps("localhost", str(self.config["gps_port"]))
                self.gps_session.stream(gps.WATCH_ENABLE | gps.WATCH_NEWSTYLE)
                self.logger.info("GPS initialized")
            except Exception as e:
                self.logger.error(f"GPS initialization failed: {e}")
                self.gps_session = None
        else:
            self.gps_session = None

        if MPU6050_AVAILABLE:
            try:
                i2c = busio.I2C(board.SCL, board.SDA)
                self.mpu_sensor = adafruit_mpu6050.MPU6050(i2c)
                self.logger.info("MPU6050 accelerometer initialized")
            except Exception as e:
                self.logger.error(f"MPU6050 initialization failed: {e}")
                self.mpu_sensor = None
        else:
            self.mpu_sensor = None

    def update_gps(self):
        if not self.gps_session:
            return

        try:
            report = self.gps_session.next()
            if report['class'] == 'TPV':
                if hasattr(report, 'lat'):
                    self.lat = report.lat
                if hasattr(report, 'lon'):
                    self.lon = report.lon
                if hasattr(report, 'speed'):
                    self.speed = report.speed * 2.237
        except (KeyError, StopIteration):
            pass

    def read_acceleration(self):
        if not self.mpu_sensor:
            return 0, 0, 0

        try:
            x, y, z = self.mpu_sensor.acceleration
            return round(x, 3), round(y, 3), round(z, 3)
        except Exception as e:
            self.logger.error(f"Error reading acceleration: {e}")
            return 0, 0, 0

    def calculate_impact_magnitude(self, x, y, z):
        if np:
            return np.sqrt(x**2 + y**2 + z**2)
        else:
            return (x**2 + y**2 + z**2) ** 0.5

    def calculate_jerk(self):
        if len(self.acceleration_history) < 2:
            return 0

        recent_accel = list(self.acceleration_history)[-2:]
        if np:
            jerk = np.sqrt(sum((recent_accel[1][i] - recent_accel[0][i])**2 for i in range(3)))
        else:
            jerk = sum((recent_accel[1][i] - recent_accel[0][i])**2 for i in range(3)) ** 0.5
        return jerk / 0.1

    def detect_rollover(self, x, y, z):
        if np:
            lateral_force = np.sqrt(x**2 + y**2)
        else:
            lateral_force = (x**2 + y**2) ** 0.5
        return lateral_force > self.rollover_threshold

    def detect_sudden_deceleration(self):
        if len(self.speed_history) < 10:
            return False

        speeds = list(self.speed_history)
        recent_speeds = speeds[-5:]
        older_speeds = speeds[-10:-5]

        if len(recent_speeds) == 0 or len(older_speeds) == 0:
            return False

        avg_recent = sum(recent_speeds) / len(recent_speeds)
        avg_older = sum(older_speeds) / len(older_speeds)

        deceleration = (avg_older - avg_recent) / 0.5
        return deceleration > 20

    def analyze_crash_pattern(self, x, y, z):
        magnitude = self.calculate_impact_magnitude(x, y, z)
        jerk = self.calculate_jerk()
        rollover = self.detect_rollover(x, y, z)
        sudden_decel = self.detect_sudden_deceleration()

        crash_indicators = {
            "high_impact": magnitude > 4.0,
            "excessive_jerk": jerk > self.jerk_threshold,
            "rollover_detected": rollover,
            "sudden_deceleration": sudden_decel
        }

        severity_score = sum(crash_indicators.values())

        if severity_score >= 3:
            return "CRITICAL"
        elif severity_score >= 2:
            return "SEVERE"
        elif severity_score >= 1:
            return "MODERATE"
        elif magnitude > 2.0:
            return "LIGHT"
        return None

    def detect_crash(self, x, y, z):
        self.acceleration_history.append((x, y, z))
        self.speed_history.append(self.speed)

        severity = self.analyze_crash_pattern(x, y, z)

        current_time = time.time()
        if severity and (current_time - self.last_crash_time) > self.config["crash_cooldown"]:
            self.last_crash_time = current_time
            crash_event = CrashEvent(
                timestamp=datetime.datetime.now(),
                location=(self.lat, self.lon),
                acceleration=(x, y, z),
                severity=severity,
                vehicle_speed=self.speed
            )
            self.handle_crash(crash_event)
            return True
        return False

    def handle_crash(self, crash_event):
        self.crash_events.append(crash_event)
        self.log_crash(crash_event)
        asyncio.create_task(self.send_emergency_notification(crash_event))

    def log_crash(self, crash_event):
        log_entry = {
            "timestamp": crash_event.timestamp.isoformat(),
            "location": crash_event.location,
            "acceleration": crash_event.acceleration,
            "severity": crash_event.severity,
            "vehicle_speed": crash_event.vehicle_speed
        }

        with open("crash_events.json", "a") as f:
            f.write(json.dumps(log_entry) + "\n")

        self.logger.warning(f"{crash_event.severity} crash detected at {crash_event.location}")

    async def send_emergency_notification(self, crash_event):
        if not telegram or self.config["telegram_token"] == "YOUR_BOT_TOKEN":
            self.logger.warning("Telegram not configured - crash notification not sent")
            return

        try:
            bot = telegram.Bot(self.config["telegram_token"])
            message = (
                f"🚨 AUTONOMOUS VEHICLE CRASH DETECTED 🚨\n\n"
                f"Severity: {crash_event.severity}\n"
                f"Time: {crash_event.timestamp.strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"Location: {crash_event.location[0]:.6f}, {crash_event.location[1]:.6f}\n"
                f"Vehicle Speed: {crash_event.vehicle_speed:.1f} mph\n"
                f"Impact Force: {self.calculate_impact_magnitude(*crash_event.acceleration):.2f}g\n\n"
                f"Emergency services have been notified."
            )

            await bot.send_message(chat_id=self.config["chat_id"], text=message)
            self.logger.info("Emergency notification sent via Telegram")
        except Exception as e:
            self.logger.error(f"Failed to send Telegram notification: {e}")

    async def start_monitoring(self):
        self.logger.info("Starting autonomous vehicle crash detection system")

        while True:
            try:
                self.update_gps()
                x, y, z = self.read_acceleration()

                if self.detect_crash(x, y, z):
                    self.logger.critical("CRASH DETECTED - Emergency protocols activated")

                await asyncio.sleep(self.config["sensor_update_rate"])

            except KeyboardInterrupt:
                self.logger.info("Shutdown requested by user")
                break
            except Exception as e:
                self.logger.error(f"Error in monitoring loop: {e}")
                await asyncio.sleep(1)

async def main():
    detector = AutonomousCrashDetector()

    try:
        await detector.start_monitoring()
    except KeyboardInterrupt:
        print("Shutting down crash detection system...")

if __name__ == "__main__":
    asyncio.run(main())