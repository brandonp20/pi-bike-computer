#!/usr/bin/python3
import sys
import os
picdir = os.path.join(os.path.dirname(os.path.realpath(__file__)), '../pic')
libdir = os.path.join(os.path.dirname(os.path.realpath(__file__)), '../lib')
if os.path.exists(libdir):
    sys.path.append(libdir)

import asyncio
from bleak import BleakScanner, BleakClient
import struct
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont
import logging
from waveshare_epd import epd1in54_V2
import time

class GarminSensor:
    SERVICE_UUID = "00001816-0000-1000-8000-00805f9b34fb"
    CSC_MEASUREMENT_UUID = "00002a5b-0000-1000-8000-00805f9b34fb"
    
    def __init__(self, name, sensor_type):
        self.name = name
        self.sensor_type = sensor_type
        self.last_wheel_event_time = None
        self.last_wheel_rev_count = None
        self.last_crank_event_time = None
        self.last_crank_rev_count = None
        self.last_speed = None
        self.last_cadence = None
        self.total_distance = 0
        self.wheel_circumference = 2.105
        self.start_time = datetime.now()
        self.last_display_update = 0
        self.update_count = 0
        self.update_interval = 1  # Update every second
        
        # Initialize E-Paper display
        logging.info("Initializing display")
        self.epd = epd1in54_V2.EPD()
        self.epd.init(False)  # False for full refresh
        self.epd.Clear(0xFF)
        
        # Create blank image for drawing
        self.image = Image.new('1', (self.epd.width, self.epd.height), 255)
        self.draw = ImageDraw.Draw(self.image)
        
        # Create separate image for numbers (partial refresh)
        self.numbers_image = Image.new('1', (self.epd.width, self.epd.height), 255)
        self.numbers_draw = ImageDraw.Draw(self.numbers_image)
        
        # Load fonts
        try:
            self.font_large = ImageFont.truetype(os.path.join(picdir, 'Font.ttc'), 64)
            self.font = ImageFont.truetype(os.path.join(picdir, 'Font.ttc'), 24)
            self.font_small = ImageFont.truetype(os.path.join(picdir, 'Font.ttc'), 16)
        except:
            logging.info("Loading default font")
            self.font_large = ImageFont.load_default()
            self.font = ImageFont.load_default()
            self.font_small = ImageFont.load_default()
        
        # Draw static elements (full refresh)
        self.draw_static_elements()
        
    def get_elapsed_time(self):
        elapsed = datetime.now() - self.start_time
        hours = int(elapsed.total_seconds() // 3600)
        minutes = int((elapsed.total_seconds() % 3600) // 60)
        seconds = int(elapsed.total_seconds() % 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    
    def draw_static_elements(self):
        # Clear the static image
        self.draw.rectangle((0, 0, self.epd.width, self.epd.height), fill=255)
        
        # Draw labels and units
        self.draw.text((5, 5), "SPD", font=self.font, fill=0)
        self.draw.text((120, 15), "km/h", font=self.font_small, fill=0)
        
        # Draw horizontal line
        self.draw.line((0, self.epd.height//2, self.epd.width, self.epd.height//2), fill=0, width=2)
        
        self.draw.text((5, self.epd.height//2 + 5), "CAD", font=self.font, fill=0)
        self.draw.text((120, self.epd.height//2 + 15), "rpm", font=self.font_small, fill=0)
        
        # Display static elements
        self.epd.display(self.epd.getbuffer(self.image))
        
    def update_display(self):
        current_time = time.time()
        if current_time - self.last_display_update < self.update_interval:
            return
            
        try:
            # Format values
            speed = self.last_speed if self.last_speed is not None else 0
            cadence = self.last_cadence if self.last_cadence is not None else 0
            distance = self.total_distance / 1000
            elapsed = self.get_elapsed_time()
            
            # Draw dynamic values onto the same image
            # Clear the areas where numbers will be drawn
            self.draw.rectangle((5, 30, 115, 95), fill=255)  # Speed area
            self.draw.rectangle((5, self.epd.height//2 + 30, 115, self.epd.height//2 + 95), fill=255)  # Cadence area
            self.draw.rectangle((5, self.epd.height - 45, self.epd.width - 5, self.epd.height - 5), fill=255)  # Time/Distance area
            
            # Draw new values
            self.draw.text((5, 30), f"{speed:.1f}", font=self.font_large, fill=0)
            self.draw.text((5, self.epd.height//2 + 30), f"{cadence:.0f}", font=self.font_large, fill=0)
            self.draw.text((5, self.epd.height - 40), f"{distance:.2f}km", font=self.font_small, fill=0)
            self.draw.text((5, self.epd.height - 20), elapsed, font=self.font_small, fill=0)
            
            self.update_count += 1
            
            # Every 10 updates, do a full refresh
            if self.update_count >= 10:
                self.epd.init(False)  # Full refresh
                self.epd.display(self.epd.getbuffer(self.image))
                self.update_count = 0
            else:
                # Partial refresh
                self.epd.init(True)  # Initialize for partial refresh
                self.epd.display_Partial(self.epd.getbuffer(self.image), 0, 0, self.epd.width, self.epd.height)
            
            self.last_display_update = current_time
            
        except Exception as e:
            logging.error(f"Error updating display: {e}")

    async def handle_data(self, sender, data):
        try:
            flags = data[0]
            index = 1
            update_needed = False
            
            # Parse wheel revolution data (speed sensor)
            if flags & 0x01:
                wheel_rev_count = struct.unpack('<L', data[index:index + 4])[0]
                index += 4
                wheel_event_time = struct.unpack('<H', data[index:index + 2])[0]
                index += 2
                
                if (self.last_wheel_event_time is not None and 
                    wheel_event_time != self.last_wheel_event_time):
                    
                    time_diff = (wheel_event_time - self.last_wheel_event_time) / 1024.0
                    if time_diff < 0:
                        time_diff += 64
                    
                    if time_diff > 0:
                        rev_diff = wheel_rev_count - self.last_wheel_rev_count
                        self.total_distance += rev_diff * self.wheel_circumference
                        speed = (rev_diff * self.wheel_circumference) / time_diff * 3.6
                        
                        if (self.last_speed is None or 
                            abs(speed - self.last_speed) > 0.5):
                            self.last_speed = speed
                            update_needed = True
                
                self.last_wheel_rev_count = wheel_rev_count
                self.last_wheel_event_time = wheel_event_time
                
            # Parse crank revolution data (cadence sensor)
            if flags & 0x02:
                crank_rev_count = struct.unpack('<H', data[index:index + 2])[0]
                index += 2
                crank_event_time = struct.unpack('<H', data[index:index + 2])[0]
                index += 2
                
                if (self.last_crank_event_time is not None and 
                    crank_event_time != self.last_crank_event_time):
                    
                    time_diff = (crank_event_time - self.last_crank_event_time) / 1024.0
                    if time_diff < 0:
                        time_diff += 64
                    
                    if time_diff > 0:
                        rev_diff = crank_rev_count - self.last_crank_rev_count
                        cadence = (rev_diff * 60) / time_diff
                        
                        if (self.last_cadence is None or 
                            abs(cadence - self.last_cadence) > 1):
                            self.last_cadence = cadence
                            update_needed = True
                
                self.last_crank_rev_count = crank_rev_count
                self.last_crank_event_time = crank_event_time
            
            # Force update every second for time display
            if time.time() - self.last_display_update >= self.update_interval:
                update_needed = True
                
            if update_needed:
                self.update_display()
                
        except Exception as e:
            logging.error(f"Error processing data: {e}")

    def cleanup(self):
        self.epd.init(False)
        self.epd.Clear(0xFF)
        self.epd.sleep()

# Rest of the script remains unchanged
async def scan_and_connect():
    print("Scanning for Bluetooth devices...")
    devices = await BleakScanner.discover()
    
    speed_sensor = None
    cadence_sensor = None
    
    for device in devices:
        if device.name:
            name_upper = device.name.upper()
            if 'SPD' in name_upper:
                speed_sensor = device
                print(f"Found speed sensor: {device.name}")
            elif 'CAD' in name_upper:
                cadence_sensor = device
                print(f"Found cadence sensor: {device.name}")
    
    if not speed_sensor and not cadence_sensor:
        print("No Garmin sensors found")
        return
    
    tasks = []
    sensor = GarminSensor("Combined", "both")
    
    if speed_sensor:
        tasks.append(connect_sensor(speed_sensor, sensor))
    
    if cadence_sensor:
        tasks.append(connect_sensor(cadence_sensor, sensor))
    
    try:
        await asyncio.gather(*tasks)
    finally:
        sensor.cleanup()

async def connect_sensor(device, sensor):
    while True:
        try:
            async with BleakClient(device) as client:
                await client.start_notify(
                    sensor.CSC_MEASUREMENT_UUID,
                    sensor.handle_data
                )
                
                while True:
                    await asyncio.sleep(1)
                    
        except Exception as e:
            logging.error(f"Lost connection to {device.name}: {str(e)}")
            logging.info("Attempting to reconnect...")
            await asyncio.sleep(5)

if __name__ == "__main__":
    try:
        # Configure logging
        logging.basicConfig(level=logging.INFO)
        
        asyncio.run(scan_and_connect())
    except KeyboardInterrupt:
        print("\nStopping sensor connections...")
    except Exception as e:
        logging.error(f"Error: {e}")
