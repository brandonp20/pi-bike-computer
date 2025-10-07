import json
import logging
from typing import Dict, Any, Optional, List

# Initialize logger for this module
logger = logging.getLogger(__name__)

class Workout:
    """
    Loads and holds the workout data from a JSON file.
    This class acts as a data container for the entire workout structure.
    """
    def __init__(self, file_path: str):
        """
        Initializes the Workout object by loading data from a JSON file.

        Args:
            file_path (str): The path to the workout JSON file.
        """
        logger.info(f"Loading workout from {file_path}")
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            
            self.title: str = data.get('title', 'Untitled Workout')
            self.intervals: List[Dict[str, Any]] = data.get('intervals', [])
            self.total_intervals = len(self.intervals)
            
            if not self.intervals:
                raise ValueError("Workout file must contain a non-empty 'intervals' list.")

            logger.info(f"Loaded workout: '{self.title}' with {self.total_intervals} intervals.")
        
        except FileNotFoundError:
            logger.error(f"Workout file not found at path: {file_path}")
            raise
        except (json.JSONDecodeError, ValueError) as e:
            logger.error(f"Error parsing workout file {file_path}: {e}")
            raise

class WorkoutEngine:
    """
    Manages the state and progression of the workout.
    This class is the "engine" that tracks your progress through the intervals.
    """
    def __init__(self, workout: Workout):
        """
        Initializes the WorkoutEngine with a loaded Workout object.

        Args:
            workout (Workout): The workout data object.
        """
        self._workout = workout
        self.current_interval_index: int = -1
        self.time_in_current_interval: float = 0.0
        self._new_interval_flag: bool = True

    def start(self):
        """Starts the first interval of the workout."""
        if self._workout.total_intervals > 0:
            self.current_interval_index = 0
            self._new_interval_flag = True
            logger.info("Workout engine started.")
        else:
            logger.warning("Cannot start workout engine: no intervals loaded.")

    def update(self, delta_time: float):
        """
        Updates the workout timer and advances to the next interval if the
        current one is complete.

        Args:
            delta_time (float): The time elapsed since the last update, in seconds.
        """
        # Do nothing if the workout hasn't started or is finished
        if self.is_finished() or self.current_interval_index == -1:
            return

        self.time_in_current_interval += delta_time
        interval = self.get_current_interval()
        
        # Check if the current interval's time is up
        if interval and self.time_in_current_interval >= interval.get('duration_seconds', 0):
            # If there's a next interval, move to it
            if self.current_interval_index < self._workout.total_intervals - 1:
                self.current_interval_index += 1
                self.time_in_current_interval = 0
                self._new_interval_flag = True
                logger.info(f"Advancing to interval {self.current_interval_index + 1}/{self._workout.total_intervals}")

    def new_interval_started(self) -> bool:
        """
        Checks if a new interval has just begun. This is a one-time flag that
        resets after being checked.

        Returns:
            bool: True if a new interval has just started, False otherwise.
        """
        if self._new_interval_flag:
            self._new_interval_flag = False
            return True
        return False

    def get_current_interval(self) -> Optional[Dict[str, Any]]:
        """
        Retrieves the data for the currently active interval.

        Returns:
            Optional[Dict[str, Any]]: A dictionary of the current interval's data,
                                      or None if the workout is not active.
        """
        if 0 <= self.current_interval_index < self._workout.total_intervals:
            return self._workout.intervals[self.current_interval_index]
        return None

    def get_next_interval_name(self) -> str:
        """
        Retrieves the name of the upcoming interval.

        Returns:
            str: The name of the next interval, or "WORKOUT END" if none.
        """
        next_index = self.current_interval_index + 1
        if 0 <= next_index < self._workout.total_intervals:
            return self._workout.intervals[next_index].get('name', 'Unnamed').upper()
        return "WORKOUT END"

    def get_time_remaining_str(self) -> str:
        """
        Calculates the time remaining in the current interval and formats it
        as a MM:SS string.

        Returns:
            str: The formatted time string (e.g., "02:59").
        """
        interval = self.get_current_interval()
        if not interval:
            return "00:00"
        
        duration = interval.get('duration_seconds', 0)
        remaining_seconds = duration - self.time_in_current_interval
        
        # Ensure the timer doesn't go below zero
        remaining_seconds = max(0, remaining_seconds)
        
        minutes, seconds = divmod(int(remaining_seconds), 60)
        return f"{minutes:02d}:{seconds:02d}"

    def is_finished(self) -> bool:
        """
        Checks if the entire workout is complete.

        Returns:
            bool: True if the last interval has been completed, False otherwise.
        """
        # The workout is finished if it's on the last interval...
        is_on_last_interval = self.current_interval_index == self._workout.total_intervals - 1
        
        if not is_on_last_interval or self.current_interval_index == -1:
            return False
            
        # ...and the time in that interval has exceeded its duration.
        last_interval = self.get_current_interval()
        is_time_up = self.time_in_current_interval >= last_interval.get('duration_seconds', 0)
        
        return is_time_up