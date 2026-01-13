import asyncio
import logging
import time
import pygame
from typing import Union

# --- Imports ---
from workout import Workout, WorkoutEngine
from display_lcd import LcdDisplayManager
from sensor import SensorManager, MockSensor

# --- Config ---
WORKOUT_FILE = 'workout.json'
USE_MOCK_SENSOR = True # Set to False for real production use

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - [%(module)s] - %(message)s'
)
logger = logging.getLogger(__name__)

def determine_feedback(speed: int, cadence: int, current_interval: dict) -> str:
    """
    Analyzes performance and returns a short feedback string.
    """
    target_spd = current_interval.get('target_speed', 0)
    target_cad = current_interval.get('target_cadence', 0)

    # Simple priority logic:
    # 1. Check Cadence (usually more important for form)
    # 2. Check Speed

    if target_cad > 0:
        if cadence < target_cad * 0.85:
            return "PEDAL FASTER!"
        elif cadence > target_cad * 1.15:
            return "SLOW DOWN CADENCE"

    if target_spd > 0:
        if speed < target_spd * 0.85:
            return "SPEED UP!"
        elif speed > target_spd * 1.15:
            return "WATCH YOUR SPEED"

    return "GOOD JOB!"

async def run_game_loop():
    """
    The main game loop.
    """
    # 1. Init Components
    display = LcdDisplayManager()
    sensor = MockSensor() if USE_MOCK_SENSOR else SensorManager()

    sensor_task = None
    if isinstance(sensor, SensorManager):
        sensor_task = asyncio.create_task(sensor.run())

    try:
        workout = Workout(WORKOUT_FILE)
        engine = WorkoutEngine(workout)
        engine.start()

        running = True
        last_time = time.monotonic()

        logger.info("Starting Game Loop...")

        while running and not engine.is_finished():
            # Calculate delta time
            current_time = time.monotonic()
            dt = current_time - last_time
            last_time = current_time

            # 1. Handle Pygame Events (Quit)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False

            # 2. Update Engine
            engine.update(dt)

            # 3. Get Data
            data = sensor.get_latest_data()
            spd = data['speed']
            cad = data['cadence']

            # 4. Determine Logic/Feedback
            current_interval = engine.get_current_interval()
            if current_interval:
                feedback = determine_feedback(spd, cad, current_interval)
                time_str = engine.get_time_remaining_str()

                # 5. Draw
                display.draw_live_screen(current_interval, spd, cad, time_str, feedback)

            # Cap framerate to ~30 FPS to save CPU
            await asyncio.sleep(0.033)

        if engine.is_finished():
            display.draw_summary_screen()
            # Show summary for 5 seconds then exit
            await asyncio.sleep(5)

    except Exception as e:
        logger.error(f"Game Loop Error: {e}", exc_info=True)
    finally:
        logger.info("Cleaning up...")
        if sensor_task:
            sensor_task.cancel()
        display.cleanup()
        logger.info("Application Exit.")

if __name__ == "__main__":
    try:
        asyncio.run(run_game_loop())
    except KeyboardInterrupt:
        pass
