import asyncio
import logging
import struct
import time
from typing import Dict

try:
    from bleak import BleakScanner, BleakClient, BleakError
except ImportError:
    logging.critical("Bluetooth library not found. Please run: pip install bleak")
    raise

# Initialize logger for this module
logger = logging.getLogger(__name__)

class SensorManager:
    """
    Manages the BLE connection and data parsing for a Cycling Speed and Cadence sensor.
    """
    # Standard Bluetooth GATT Service and Characteristic UUIDs for CSC
    CSC_SERVICE_UUID = "00001816-0000-1000-8000-00805f9b34fb"
    CSC_MEASUREMENT_UUID = "00002a5b-0000-1000-8000-00805f9b34fb"
    
    # --- Sensor Configuration ---
    # Set this to your wheel's circumference in meters.
    # Common sizes: 700x23c=2.096, 700x25c=2.105, 700x28c=2.136
    WHEEL_CIRCUMFERENCE_METERS = 2.105

    def __init__(self):
        """Initializes the sensor state variables."""
        self.speed_kmh: float = 0.0
        self.cadence_rpm: int = 0
        
        # Internal state for calculating deltas
        self.last_wheel_event_time: int = 0
        self.last_wheel_rev_count: int = 0
        self.last_crank_event_time: int = 0
        self.last_crank_rev_count: int = 0

    def _notification_callback(self, sender: int, data: bytearray):
        """
        Callback triggered on receipt of BLE data. This is where the raw
        byte data from the sensor is parsed into meaningful numbers.
        """
        flags = data[0]
        index = 1

        # --- Wheel (Speed) Data Parsing ---
        if flags & 0x01:  # Check if Wheel Revolution Data is present
            wheel_rev_count = struct.unpack_from('<L', data, index)[0]
            index += 4
            wheel_event_time = struct.unpack_from('<H', data, index)[0] # Unit is 1/1024s
            index += 2

            if self.last_wheel_rev_count > 0: # Avoid calculation on first data packet
                rev_diff = wheel_rev_count - self.last_wheel_rev_count
                # Handle 16-bit timer overflow with a bitwise AND
                time_diff = (wheel_event_time - self.last_wheel_event_time) & 0xFFFF
                
                if time_diff > 0:
                    time_seconds = time_diff / 1024.0
                    distance_meters = rev_diff * self.WHEEL_CIRCUMFERENCE_METERS
                    speed_mps = distance_meters / time_seconds
                    self.speed_kmh = speed_mps * 3.6

            self.last_wheel_rev_count = wheel_rev_count
            self.last_wheel_event_time = wheel_event_time

        # --- Crank (Cadence) Data Parsing ---
        if flags & 0x02:  # Check if Crank Revolution Data is present
            crank_rev_count = struct.unpack_from('<H', data, index)[0]
            index += 2
            crank_event_time = struct.unpack_from('<H', data, index)[0] # Unit is 1/1024s
            index += 2
            
            if self.last_crank_rev_count > 0: # Avoid calculation on first data packet
                rev_diff = crank_rev_count - self.last_crank_rev_count
                time_diff = (crank_event_time - self.last_crank_event_time) & 0xFFFF

                if time_diff > 0:
                    time_seconds = time_diff / 1024.0
                    # Revolutions per minute = (revs / time_in_seconds) * 60
                    self.cadence_rpm = int((rev_diff * 60) / time_seconds)

            self.last_crank_rev_count = crank_rev_count
            self.last_crank_event_time = crank_event_time

    def get_latest_data(self) -> Dict[str, int]:
        """
        Provides the most recent sensor data to the application, rounded to integers.
        This is the primary interface for the main application loop.
        """
        return {
            'speed': int(self.speed_kmh),
            'cadence': int(self.cadence_rpm)
        }

    async def run(self):
        """
        The main async loop for the sensor. It continuously scans for, connects to,
        and handles data from the BLE sensor. Includes reconnection logic.
        """
        while True:
            device = None
            try:
                logger.info("Scanning for a Cycling Speed and Cadence sensor...")
                # Scan for devices that advertise the CSC service UUID
                device = await BleakScanner.find_device_by_service_uuids(
                    [self.CSC_SERVICE_UUID], timeout=10.0
                )

                if device is None:
                    logger.warning("No sensor found. Retrying in 10 seconds...")
                    await asyncio.sleep(10)
                    continue

                logger.info(f"Found sensor: {device.name} ({device.address})")
                
                async with BleakClient(device) as client:
                    logger.info("Connected to sensor. Starting notifications...")
                    # Subscribe to the characteristic that sends measurements
                    await client.start_notify(
                        self.CSC_MEASUREMENT_UUID, self._notification_callback
                    )
                    
                    # Stay connected and alive
                    while client.is_connected:
                        await asyncio.sleep(1.0)
                
                # This block is reached when the client disconnects gracefully
                logger.warning(f"Sensor '{device.name}' disconnected.")

            except BleakError as e:
                logger.error(f"Bluetooth Error: {e}. Retrying...")
            except Exception as e:
                logger.error(f"An unexpected error occurred in SensorManager: {e}")
            finally:
                # Reset values on disconnect to avoid showing stale data
                self.speed_kmh = 0.0
                self.cadence_rpm = 0
                self.last_wheel_rev_count = 0
                self.last_crank_rev_count = 0
                # Wait a bit before starting the scan again
                await asyncio.sleep(5)


class MockSensor:
    """
    A fake sensor for testing the application without needing Bluetooth hardware.
    It provides the same interface as the real SensorManager.
    """
    def get_latest_data(self) -> Dict[str, int]:
        """
        Generates semi-random but realistic-looking data.
        The values change based on the system time to simulate a live ride.
        """
        return {
            'speed': 20 + int(time.time()) % 5,  # Speed cycles between 20-24
            'cadence': 85 + int(time.time()) % 10 # Cadence cycles between 85-94
        }