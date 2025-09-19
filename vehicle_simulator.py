import random
import time
import json
from datetime import datetime

try:
    import numpy as np
except ImportError:
    print("Warning: numpy not installed. Using math instead.")
    np = None

class VehicleSimulator:
    def __init__(self):
        self.speed = 0
        self.acceleration = [0, 0, 1]
        self.location = [40.7128, -74.0060]
        self.is_crashed = False

    def simulate_normal_driving(self):
        self.speed = max(0, self.speed + random.uniform(-2, 3))
        self.speed = min(80, self.speed)

        vibration = random.uniform(-0.2, 0.2)
        self.acceleration = [
            random.uniform(-0.5, 0.5) + vibration,
            random.uniform(-0.3, 0.3) + vibration,
            1.0 + random.uniform(-0.1, 0.1)
        ]

        self.location[0] += random.uniform(-0.0001, 0.0001)
        self.location[1] += random.uniform(-0.0001, 0.0001)

    def simulate_crash(self, crash_type="frontal"):
        self.is_crashed = True

        if crash_type == "frontal":
            self.acceleration = [
                random.uniform(-8, -15),
                random.uniform(-2, 2),
                random.uniform(-3, 3)
            ]
        elif crash_type == "side":
            self.acceleration = [
                random.uniform(-3, 3),
                random.uniform(-10, -15),
                random.uniform(-2, 2)
            ]
        elif crash_type == "rollover":
            self.acceleration = [
                random.uniform(-5, 5),
                random.uniform(-5, 5),
                random.uniform(-8, -12)
            ]

        self.speed = max(0, self.speed * 0.1)

    def get_sensor_data(self):
        return {
            "acceleration": self.acceleration,
            "speed": self.speed,
            "location": self.location,
            "timestamp": datetime.now().isoformat()
        }

def run_simulation():
    simulator = VehicleSimulator()

    print("Vehicle Crash Detection Simulator")
    print("Normal driving for 10 seconds, then simulating crash...")

    for i in range(100):
        if i == 70:
            crash_types = ["frontal", "side", "rollover"]
            crash_type = random.choice(crash_types)
            print(f"\nSimulating {crash_type} crash!")
            simulator.simulate_crash(crash_type)
        else:
            simulator.simulate_normal_driving()

        data = simulator.get_sensor_data()
        x, y, z = data["acceleration"]
        if np:
            magnitude = np.sqrt(x**2 + y**2 + z**2)
        else:
            magnitude = (x**2 + y**2 + z**2) ** 0.5

        print(f"Time: {i*0.1:.1f}s | Speed: {data['speed']:.1f} mph | "
              f"Accel: ({x:.2f}, {y:.2f}, {z:.2f}) | Magnitude: {magnitude:.2f}g")

        if magnitude > 6.0:
            print("🚨 SEVERE CRASH DETECTED!")
        elif magnitude > 4.0:
            print("⚠️  MODERATE CRASH DETECTED!")
        elif magnitude > 2.5:
            print("⚡ LIGHT IMPACT DETECTED!")

        time.sleep(0.1)

if __name__ == "__main__":
    run_simulation()