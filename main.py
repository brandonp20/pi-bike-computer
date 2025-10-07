import asyncio
import logging
from typing import Union

# --- Import the classes from your other modules ---
from workout import Workout, WorkoutEngine
from display import EInkDisplayManager
from sensor import SensorManager, MockSensor

# --- Application Configuration ---
# This is the main configuration point for the application.

# Set the path to your workout definition file.
WORKOUT_FILE = 'workout.json'

# Set how long the "Get Ready" screen is shown between intervals (in seconds).
TRANSITION_SCREEN_DURATION_S = 5

# Set to True to use the MockSensor for testing without hardware.
# Set to False to connect to a real BLE sensor.
USE_MOCK_SENSOR = False

# --- Setup Logging ---
# Configures the format and level for log messages.
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - [%(module)s] - %(message)s'
)
logger = logging.getLogger(__name__)


async def run_workout_logic(
    display: EInkDisplayManager,
    sensor: Union[SensorManager, MockSensor],
    engine: WorkoutEngine,
    workout: Workout
):
    """
    The core loop that runs the workout UI and state changes.
    This function is responsible for the user-facing experience.
    """
    logger.info("Starting workout sequence in 3 seconds...")
    await asyncio.sleep(3)
    engine.start()

    last_update_time = time.monotonic()

    while not engine.is_finished():
        current_time = time.monotonic()
        delta_time = current_time - last_update_time
        last_update_time = current_time

        # Update the workout engine's internal state (timers, etc.)
        engine.update(delta_time)

        # Check if the engine has advanced to a new interval
        if engine.new_interval_started():
            current_interval = engine.get_current_interval()
            next_interval_name = engine.get_next_interval_name()
            
            # 1. Show the "Get Ready" transition screen
            display.show_transition_screen(
                engine.current_interval_index,
                workout.total_intervals,
                next_interval_name
            )
            await asyncio.sleep(TRANSITION_SCREEN_DURATION_S)
            
            # 2. Draw the static layout for the new live interval screen
            display.show_live_screen_layout(current_interval)

        # 3. Update the live data on the screen every second
        sensor_data = sensor.get_latest_data()
        time_str = engine.get_time_remaining_str()
        display.update_live_data(
            speed=sensor_data['speed'],
            cadence=sensor_data['cadence'],
            time_str=time_str
        )

        await asyncio.sleep(1)
    
    # This block is reached when engine.is_finished() returns True
    display.show_summary_screen()
    logger.info("Workout finished.")


async def main():
    """
    The main application orchestrator. It initializes all components and
    runs the sensor and workout logic concurrently.
    """
    display = EInkDisplayManager()
    sensor = MockSensor() if USE_MOCK_SENSOR else SensorManager()
    
    # The sensor needs to run in the background to continuously listen for data.
    # We create it as a concurrent "task".
    sensor_task = None
    if isinstance(sensor, SensorManager):
        sensor_task = asyncio.create_task(sensor.run())
    
    workout_task = None
    try:
        # Load the workout definition
        workout = Workout(WORKOUT_FILE)
        engine = WorkoutEngine(workout)
        
        # The main workout UI logic also runs as a concurrent task.
        workout_task = asyncio.create_task(
            run_workout_logic(display, sensor, engine, workout)
        )
        
        # Create a list of tasks that need to run.
        tasks_to_run = [t for t in [sensor_task, workout_task] if t]
        
        # This is the main "wait" point. The program will run until one of the
        # tasks finishes (e.g., workout completes) or fails.
        done, pending = await asyncio.wait(
            tasks_to_run,
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Once one task is done, we cancel the others to ensure a clean shutdown.
        for task in pending:
            task.cancel()

    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Shutdown signal received.")
    except Exception as e:
        logger.error(f"An unexpected error occurred in main: {e}", exc_info=True)
    finally:
        logger.info("Shutting down application...")
        # Cleanly cancel all tasks before exiting.
        all_tasks = [t for t in [sensor_task, workout_task] if t]
        for task in all_tasks:
            if task and not task.done():
                task.cancel()
        
        # Wait for all cancellations to complete.
        if all_tasks:
            await asyncio.gather(*all_tasks, return_exceptions=True)
        
        # Finally, put the display to sleep.
        display.cleanup()
        logger.info("Application has been shut down.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        # This helps catch Ctrl+C during the initial setup phase.
        logger.info("Keyboard interrupt during startup.")