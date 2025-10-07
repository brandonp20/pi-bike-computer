#!/usr/bin/python3
import sys
import os
import asyncio
import struct
import time
import logging
from datetime import datetime
from typing import Optional, Callable

from bleak import BleakScanner, BleakClient, BleakError
from PIL import Image, ImageDraw, ImageFont
from waveshare_epd import epd1in54_V2

# --- Configuration ---
class Config:
    """Groups all configuration constants."""
    # Paths
    PIC_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'pic')
    LIB_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'lib')
    FONT_FILE = os.path.join(PIC_DIR, 'Font.ttc')

    # BLE Service UUIDs
    CSC_SERVICE_UUID = "00001816-0000-1000-8000-00805f9b34fb"
    CSC_MEASUREMENT_UUID = "00002a5b-0000-1000-8000-00805f9b34fb"

    # Cycling constants
    WHEEL_CIRCUMFERENCE_METERS = 2.105  # 700x25c wheel

    # Display settings
    DISPLAY_UPDATE_INTERVAL_SECONDS = 1.0  # Update at most once per second
    FULL_REFRESH_COUNT = 10  # Perform a full refresh every 10 partial updates

# --- Add lib directory to path ---
if os.path.exists(Config.LIB_DIR):
    sys.path.append(Config.LIB_DIR)

# --- Setup Logging ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


class DisplayManager:
    """Manages all operations related to the e-paper display."""

    def __init__(self):
        """Initializes the display, fonts, and static layout."""
        logging.info("Initializing e-paper display...")
        self.epd = epd1in54_V2.EPD()
        self.epd.init(False)  # Initial full refresh
        self.epd.Clear(0xFF)

        self.width = self.epd.width
        self.height = self.epd.height
        
        self.image = Image.new('1', (self.width, self.height), 255)
        self.draw = ImageDraw.Draw(self.image)
        
        self._load_fonts()
        self._draw_static_layout()
        
        self.last_display_update_time = 0
        self.update_count = 0

    def _load_fonts(self):
        """Loads custom fonts, with a fallback to the default font."""
        try:
            self.font_large = ImageFont.truetype(Config.FONT_FILE, 64)
            self.font_medium = ImageFont.truetype(Config.FONT_FILE, 24)
            self.font_small = ImageFont.truetype(Config.FONT_FILE, 16)
        except IOError:
            logging.warning("Custom font not found. Loading default font.")
            self.font_large = ImageFont.load_default()
            self.font_medium = ImageFont.load_default()
            self.font_small = ImageFont.load_default()

    def _draw_static_layout(self):
        """Draws the non-changing elements of the UI to the buffer."""
        self.draw.rectangle((0, 0, self.width, self.height), fill=255)
        
        # Speed section
        self.draw.text((5, 5), "SPD", font=self.font_medium, fill=0)
        self.draw.text((120, 15), "km/h", font=self.font_small, fill=0)
        
        # Cadence section
        self.draw.line((0, self.height // 2, self.width, self.height // 2), fill=0, width=2)
        self.draw.text((5, self.height // 2 + 5), "CAD", font=self.font_medium, fill=0)
        self.draw.text((120, self.height // 2 + 15), "rpm", font=self.font_small, fill=0)
        
        # Perform a full refresh to display the static layout
        self.epd.display(self.epd.getbuffer(self.image))

    def update_display(self, speed: float, cadence: int, distance: float, elapsed_time: str):
        """
        Updates the dynamic data on the display (speed, cadence, etc.).
        Manages partial and full refreshes.
        """
        current_time = time.monotonic()
        if current_time - self.last_display_update_time < Config.DISPLAY_UPDATE_INTERVAL_SECONDS:
            return

        # Clear previous dynamic values by drawing white rectangles
        self.draw.rectangle((5, 30, 115, 95), fill=255)  # Speed area
        self.draw.rectangle((5, self.height // 2 + 30, 115, self.height // 2 + 95), fill=255)  # Cadence area
        self.draw.rectangle((5, self.height - 45, self.width - 5, self.height - 5), fill=255) # Info area
        
        # Draw new values
        self.draw.text((5, 30), f"{speed:.1f}", font=self.font_large, fill=0)
        self.draw.text((5, self.height // 2 + 30), f"{cadence}", font=self.font_large, fill=0)
        self.draw.text((5, self.height - 40), f"Dist: {distance / 1000:.2f}km", font=self.font_small, fill=0)
        self.draw.text((5, self.height - 20), f"Time: {elapsed_time}", font=self.font_small, fill=0)
        
        if self.update_count >= Config.FULL_REFRESH_COUNT:
            self.epd.init(False) # Init for full refresh
            self.epd.display(self.epd.getbuffer(self.image))
            self.update_count = 0
        else:
            self.epd.init(True) # Init for partial refresh
            # In the original library, `display_Partial` might not exist. 
            # The common way is to send the buffer to `display` after partial init.
            # Assuming the library uses `display` for both based on `init`.
            self.epd.display(self.epd.getbuffer(self.image))
            self.update_count += 1
            
        self.last_display_update_time = current_time

    def cleanup(self):
        """Clears the display and puts it to sleep."""
        logging.info("Cleaning up display...")
        self.epd.init(False)
        self.epd.Clear(0xFF)
        self.epd.sleep()
        logging.info("Display is now in sleep mode.")


class CyclingSensor:
    """Processes and holds the state for a cycling speed and cadence sensor."""

    def __init__(self):
        """Initializes the sensor state variables."""
        self.last_wheel_event_time: Optional[int] = None
        self.last_wheel_rev_count: Optional[int] = None
        self.last_crank_event_time: Optional[int] = None
        self.last_crank_rev_count: Optional[int] = None

        self.speed_kmh: float = 0.0
        self.cadence_rpm: int = 0
        self.total_distance_meters: float = 0.0

    def handle_notification_data(self, data: bytearray) -> bool:
        """
        Parses raw BLE notification data and updates sensor state.
        Returns True if the data resulted in a state change, False otherwise.
        """
        flags = data[0]
        index = 1
        data_changed = False

        # --- Wheel (Speed) Data ---
        if flags & 0x01:
            wheel_rev_count = struct.unpack('<L', data[index:index + 4])[0]
            index += 4
            wheel_event_time = struct.unpack('<H', data[index:index + 2])[0] # 1/1024s
            index += 2

            if self.last_wheel_event_time is not None:
                rev_diff = wheel_rev_count - self.last_wheel_rev_count
                time_diff = (wheel_event_time - self.last_wheel_event_time) & 0xFFFF
                
                if time_diff > 0:
                    time_seconds = time_diff / 1024.0
                    distance_meters = rev_diff * Config.WHEEL_CIRCUMFERENCE_METERS
                    self.total_distance_meters += distance_meters
                    speed_mps = distance_meters / time_seconds
                    self.speed_kmh = speed_mps * 3.6
                    data_changed = True

            self.last_wheel_rev_count = wheel_rev_count
            self.last_wheel_event_time = wheel_event_time

        # --- Crank (Cadence) Data ---
        if flags & 0x02:
            crank_rev_count = struct.unpack('<H', data[index:index + 2])[0]
            index += 2
            crank_event_time = struct.unpack('<H', data[index:index + 2])[0] # 1/1024s
            index += 2
            
            if self.last_crank_event_time is not None:
                rev_diff = crank_rev_count - self.last_crank_rev_count
                time_diff = (crank_event_time - self.last_crank_event_time) & 0xFFFF

                if time_diff > 0:
                    time_seconds = time_diff / 1024.0
                    self.cadence_rpm = int((rev_diff * 60) / time_seconds)
                    data_changed = True

            self.last_crank_rev_count = crank_rev_count
            self.last_crank_event_time = crank_event_time
            
        return data_changed


class DeviceManager:
    """Manages BLE device discovery, connection, and data handling orchestration."""

    def __init__(self, display: DisplayManager, sensor: CyclingSensor):
        self.display = display
        self.sensor = sensor
        self.start_time = datetime.now()
        self.last_update_time = 0

    def _get_elapsed_time(self) -> str:
        """Formats the elapsed time since the script started."""
        elapsed = datetime.now() - self.start_time
        hours, remainder = divmod(int(elapsed.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def _notification_callback(self, sender: int, data: bytearray):
        """Callback triggered on receipt of BLE data."""
        data_changed = self.sensor.handle_notification_data(data)
        # Always update to refresh the timer, even if sensor data is unchanged
        self.display.update_display(
            speed=self.sensor.speed_kmh,
            cadence=self.sensor.cadence_rpm,
            distance=self.sensor.total_distance_meters,
            elapsed_time=self._get_elapsed_time()
        )

    async def run(self):
        """Main loop to scan for, connect to, and manage the sensor device."""
        while True:
            try:
                logging.info("Scanning for a Cycling Speed and Cadence sensor...")
                device = await BleakScanner.find_device_by_service_uuids(
                    [Config.CSC_SERVICE_UUID], timeout=10.0
                )

                if device is None:
                    logging.warning("No sensor found. Retrying in 10 seconds...")
                    await asyncio.sleep(10)
                    continue

                logging.info(f"Found sensor: {device.name} ({device.address})")
                
                async with BleakClient(device) as client:
                    logging.info("Connected to sensor. Starting notifications...")
                    await client.start_notify(
                        Config.CSC_MEASUREMENT_UUID, self._notification_callback
                    )
                    logging.info("Notifications started. Monitoring data...")
                    
                    # Keep the connection alive
                    while client.is_connected:
                        await asyncio.sleep(1.0)
                        # The callback handles display updates, but we can force one here
                        # for the timer if no data is received.
                        self.display.update_display(
                            speed=self.sensor.speed_kmh,
                            cadence=self.sensor.cadence_rpm,
                            distance=self.sensor.total_distance_meters,
                            elapsed_time=self._get_elapsed_time()
                        )


            except BleakError as e:
                logging.error(f"Bluetooth Error: {e}. Reconnecting in 10 seconds...")
            except Exception as e:
                logging.error(f"An unexpected error occurred: {e}")
            
            logging.info("Lost connection or failed to connect.")
            # Reset sensor values on disconnect to avoid stale data
            self.sensor.speed_kmh = 0.0
            self.sensor.cadence_rpm = 0
            await asyncio.sleep(10)


async def main():
    """Initializes and runs the application components."""
    display = None
    try:
        display = DisplayManager()
        sensor = CyclingSensor()
        device_manager = DeviceManager(display, sensor)
        await device_manager.run()
    except asyncio.CancelledError:
        logging.info("Application cancelled.")
    finally:
        if display:
            display.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Shutdown signal received.")
