#include "reset.h"

void reset_device() {
  DPRINTF("Resetting the device\n");

  save_and_disable_interrupts();
  // watchdog_enable(RESET_WATCHDOG_TIMEOUT, 0);
  watchdog_reboot(0, 0, RESET_WATCHDOG_TIMEOUT);
  // 20 ms timeout, for example, then the chip will reset
  while (1) {
    // Wait for the reset (tight_loop_contents(): EmuMD stops the firmware's
    // thread at a wait like it; on the RP it is nothing)
    DPRINTF("Waiting for the device to reset\n");
    tight_loop_contents();
  }
  DPRINTF("You should never reach this point\n");
}

void reset_deviceAndEraseFlash() {
  // Erase the settings
  DPRINTF("Erasing the flash memory\n");
  settings_erase(gconfig_getContext());
  DPRINTF("Erasing the app lookup table\n");
  sleep_ms(SEC_TO_MS);

  // Reset the device
  DPRINTF("Resetting the device\n");
  reset_device();
}