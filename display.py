import logging
import os
from typing import Dict, Any

try:
    from waveshare_epd import epd1in54_V2
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    logging.critical("Required libraries for display not found. Please run: pip install waveshare-epd Pillow")
    raise

# Initialize logger for this module
logger = logging.getLogger(__name__)

# --- Configuration ---
# Define paths relative to this file's location.
# This makes the script runnable from any directory.
CURRENT_DIR = os.path.dirname(os.path.realpath(__file__))
PIC_DIR = os.path.join(CURRENT_DIR, 'pic')
FONT_FILE = os.path.join(PIC_DIR, 'Font.ttc')


class EInkDisplayManager:
    """
    Manages all drawing operations for the Waveshare 1.54inch e-Paper V2 display.
    This class abstracts away all the PIL and e-ink library specifics.
    """
    def __init__(self):
        """Initializes the display, screen dimensions, and fonts."""
        logger.info("Initializing e-paper display...")
        try:
            self.epd = epd1in54_V2.EPD()
            self.width = self.epd.width
            self.height = self.epd.height
            self._load_fonts()
            # This image is used for the live screen and is kept in memory
            self.live_image = Image.new('1', (self.width, self.height), 255)
            self.live_draw = ImageDraw.Draw(self.live_image)
            logger.info("E-paper display initialized successfully.")
        except Exception as e:
            logger.error(f"Failed to initialize e-paper display. Is it connected properly? Error: {e}")
            # You might want to create a dummy EPD object here for testing without hardware
            self.epd = None 

    def _load_fonts(self):
        """Loads required fonts, with a fallback to a default font."""
        try:
            logger.info(f"Loading font from {FONT_FILE}")
            # Prepare fonts of different sizes for the various UI elements
            self.font_large = ImageFont.truetype(FONT_FILE, 60)
            self.font_medium = ImageFont.truetype(FONT_FILE, 24)
            self.font_small = ImageFont.truetype(FONT_FILE, 18)
        except IOError:
            logger.warning(f"Custom font not found at {FONT_FILE}. Using default font.")
            self.font_large = ImageFont.load_default()
            self.font_medium = ImageFont.load_default()
            self.font_small = ImageFont.load_default()

    def _full_refresh(self, image: Image):
        """Helper to perform a full, clean refresh of the display."""
        if not self.epd: return
        self.epd.init(False)  # False = full refresh mode
        self.epd.display(self.epd.getbuffer(image))

    def _partial_refresh(self, image: Image):
        """Helper to perform a fast, partial refresh of the display."""
        if not self.epd: return
        self.epd.init(True)  # True = partial refresh mode
        self.epd.display(self.epd.getbuffer(image))

    def show_transition_screen(self, interval_index: int, total_intervals: int, next_name: str):
        """
        Shows the 'Get Ready' screen between intervals using a full refresh.

        Args:
            interval_index (int): The index of the interval that just finished.
            total_intervals (int): The total number of intervals in the workout.
            next_name (str): The name of the upcoming interval.
        """
        logger.info(f"Displaying transition screen for interval {interval_index + 2}")
        image = Image.new('1', (self.width, self.height), 255)  # White background
        draw = ImageDraw.Draw(image)

        # Center-align text for a cleaner look
        next_interval_num_text = f"NEXT: {interval_index + 2} / {total_intervals}"
        w_num, h_num = draw.textsize(next_interval_num_text, font=self.font_medium)
        draw.text(((self.width - w_num) / 2, 30), next_interval_num_text, font=self.font_medium, fill=0)

        w_name, h_name = draw.textsize(next_name, font=self.font_medium)
        draw.text(((self.width - w_name) / 2, 80), next_name, font=self.font_medium, fill=0)
        
        self._full_refresh(image)

    def show_live_screen_layout(self, current_interval: Dict[str, Any]):
        """
        Draws the static parts of the main workout screen. This should be called
        once at the beginning of an interval, using a full refresh.

        Args:
            current_interval (Dict[str, Any]): The data for the current interval.
        """
        logger.info("Displaying new live screen layout.")
        # Re-initialize the drawing canvas for the live screen
        self.live_image = Image.new('1', (self.width, self.height), 255)
        self.live_draw = ImageDraw.Draw(self.live_image)

        # Draw static labels
        self.live_draw.text((15, 5), "ACTUAL | TARGET", font=self.font_small, fill=0)
        self.live_draw.line((0, 30, self.width, 30), fill=0, width=2)
        
        self.live_draw.text((5, 45), "SPD:", font=self.font_medium, fill=0)
        self.live_draw.text((5, 105), "CAD:", font=self.font_medium, fill=0)

        # Draw targets for this specific interval
        self.live_draw.text((130, 45), f"{current_interval.get('target_speed', 0)}", font=self.font_large, fill=0)
        self.live_draw.text((130, 105), f"{current_interval.get('target_cadence', 0)}", font=self.font_large, fill=0)

        self.live_draw.line((0, 165, self.width, 165), fill=0, width=2)
        # Draw current interval name
        self.live_draw.text((5, 172), current_interval.get('name', '').upper(), font=self.font_small, fill=0)
        
        self._full_refresh(self.live_image)

    def update_live_data(self, speed: int, cadence: int, time_str: str):
        """
        Updates only the dynamic numbers (actuals, time) on the live screen
        using an efficient partial refresh.

        Args:
            speed (int): The current speed.
            cadence (int): The current cadence.
            time_str (str): The formatted time remaining string (e.g., "01:45").
        """
        # Clear old numbers by drawing white rectangles over their previous positions
        self.live_draw.rectangle((60, 45, 125, 95), fill=255)   # SPD actual value
        self.live_draw.rectangle((60, 105, 125, 155), fill=255) # CAD actual value
        self.live_draw.rectangle((120, 172, 195, 195), fill=255)# Time remaining value
        
        # Draw new numbers
        self.live_draw.text((60, 45), f"{speed}", font=self.font_large, fill=0)
        self.live_draw.text((60, 105), f"{cadence}", font=self.font_large, fill=0)
        self.live_draw.text((130, 172), time_str, font=self.font_small, fill=0)

        self._partial_refresh(self.live_image)
    
    def show_summary_screen(self):
        """Displays a final workout completion screen."""
        logger.info("Displaying summary screen.")
        image = Image.new('1', (self.width, self.height), 255)
        draw = ImageDraw.Draw(image)
        
        text1 = "WORKOUT"
        text2 = "COMPLETE"
        w1, h1 = draw.textsize(text1, font=self.font_medium)
        w2, h2 = draw.textsize(text2, font=self.font_medium)

        draw.text(((self.width - w1) / 2, 50), text1, font=self.font_medium, fill=0)
        draw.text(((self.width - w2) / 2, 90), text2, font=self.font_medium, fill=0)
        
        self._full_refresh(image)

    def cleanup(self):
        """Clears the screen and puts the display to sleep to save power."""
        if not self.epd: return
        logger.info("Cleaning up display...")
        self.epd.init(False)
        self.epd.Clear(0xFF)
        self.epd.sleep()
        logger.info("Display is now in sleep mode.")