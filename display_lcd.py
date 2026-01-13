import logging
import pygame
import os
from typing import Dict, Any, Tuple

# Initialize logger for this module
logger = logging.getLogger(__name__)

# Colors
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GRAY = (50, 50, 50)
GREEN = (0, 200, 0)
YELLOW = (200, 200, 0)
RED = (200, 0, 0)
BLUE = (0, 100, 255)

class LcdDisplayManager:
    """
    Manages the Pygame display for the 7" LCD.
    """
    def __init__(self, width: int = 800, height: int = 480):
        """
        Initializes the Pygame window and fonts.
        """
        logger.info("Initializing LCD Display...")
        # Check if pygame is initialized
        if not pygame.get_init():
            pygame.init()

        # Set up display
        self.width = width
        self.height = height
        # Use FULLSCREEN or simple window based on needs.
        # For development we might use windowed mode.
        # self.screen = pygame.display.set_mode((width, height), pygame.FULLSCREEN)
        self.screen = pygame.display.set_mode((width, height))
        pygame.display.set_caption("Bike Workout HUD")

        # Load Fonts
        self.font_large = pygame.font.SysFont(None, 120)
        self.font_medium = pygame.font.SysFont(None, 60)
        self.font_small = pygame.font.SysFont(None, 40)

        self.feedback_message = ""
        self.feedback_color = WHITE

        logger.info("LCD Display Initialized.")

    def _get_color_for_metric(self, actual: int, target: int) -> Tuple[int, int, int]:
        """
        Returns a color based on how close the actual value is to the target.
        """
        if target == 0:
            return WHITE

        diff = abs(actual - target)
        percent_diff = diff / target

        if percent_diff < 0.1: # Within 10%
            return GREEN
        elif percent_diff < 0.2: # Within 20%
            return YELLOW
        else:
            return RED

    def draw_live_screen(self, current_interval: Dict[str, Any], speed: int, cadence: int, time_str: str, feedback: str):
        """
        Draws the main game screen with gauges and feedback.
        """
        self.screen.fill(BLACK)

        # 1. Top Header: Interval Name & Time
        interval_name = current_interval.get('name', 'N/A').upper()
        header_text = f"{interval_name}  |  {time_str}"
        text_surf = self.font_medium.render(header_text, True, WHITE)
        # Center the header
        self.screen.blit(text_surf, (self.width // 2 - text_surf.get_width() // 2, 20))

        # Draw a separator line
        pygame.draw.line(self.screen, GRAY, (20, 80), (self.width - 20, 80), 3)

        # 2. Main Metrics (Speed & Cadence)
        # We will split the screen into Left (Speed) and Right (Cadence)

        target_speed = current_interval.get('target_speed', 0)
        target_cadence = current_interval.get('target_cadence', 0)

        # --- Speed Section (Left) ---
        spd_color = self._get_color_for_metric(speed, target_speed)

        # Label
        lbl_spd = self.font_small.render("SPEED (km/h)", True, GRAY)
        self.screen.blit(lbl_spd, (100, 100))

        # Target
        tgt_spd = self.font_small.render(f"Target: {target_speed}", True, GRAY)
        self.screen.blit(tgt_spd, (100, 140))

        # Actual Value (Large)
        val_spd = self.font_large.render(str(speed), True, spd_color)
        self.screen.blit(val_spd, (100, 180))

        # --- Cadence Section (Right) ---
        cad_color = self._get_color_for_metric(cadence, target_cadence)

        # Label
        lbl_cad = self.font_small.render("CADENCE (rpm)", True, GRAY)
        self.screen.blit(lbl_cad, (self.width - 300, 100))

        # Target
        tgt_cad = self.font_small.render(f"Target: {target_cadence}", True, GRAY)
        self.screen.blit(tgt_cad, (self.width - 300, 140))

        # Actual Value (Large)
        val_cad = self.font_large.render(str(cadence), True, cad_color)
        self.screen.blit(val_cad, (self.width - 300, 180))

        # 3. Feedback Zone (Bottom)
        pygame.draw.line(self.screen, GRAY, (20, 300), (self.width - 20, 300), 3)

        # Determine color for feedback message based on the message content roughly
        # Or pass color as argument. For now let's infer or use a default.
        msg_color = WHITE
        if "GREAT" in feedback or "GOOD" in feedback:
            msg_color = GREEN
        elif "FASTER" in feedback or "UP" in feedback:
            msg_color = RED
        elif "SLOW" in feedback:
            msg_color = YELLOW

        fb_surf = self.font_medium.render(feedback, True, msg_color)
        self.screen.blit(fb_surf, (self.width // 2 - fb_surf.get_width() // 2, 350))

        pygame.display.flip()

    def draw_summary_screen(self):
        """
        Displays the final summary.
        """
        self.screen.fill(BLACK)
        text = self.font_large.render("WORKOUT COMPLETE!", True, GREEN)
        self.screen.blit(text, (self.width // 2 - text.get_width() // 2, self.height // 2 - 50))
        pygame.display.flip()

    def cleanup(self):
        pygame.quit()
