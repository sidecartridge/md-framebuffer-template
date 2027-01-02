/**
 * File: st_session.c
 * Description: The ST's hello at every boot; see st_session.h.
 */

#include "st_session.h"

#include "aconfig.h"
#include "cart_shared.h"
#include "constants.h"
#include "debug.h"
#include "pico/multicore.h"
#include "pico/stdlib.h"
#include "reset.h"
#include "settings.h"

/* As in md-microfirmware-template: how long the ST is shown CMD_RESET, and the
 * app's own mode it comes back to, its setup menu. */
#define SENTINEL_HOLD_MS 500
#define APP_MODE_SETUP 255

static uint8_t s_tos_hi;
static uint8_t s_tos_lo;
static uint8_t s_machine;
static uint16_t s_tos_version;
static bool s_boot_pending;
/* Hellos seen since the RP started, and the features the ST reported after
 * the last one; readable over SWD by their symbols. */
uint32_t stSessionHellos = 0;
uint32_t stSessionFeatures = 0;

void st_session_consume_rom3_sample(uint16_t sample) {
  uint8_t value = (uint8_t)(sample & 0xFFu);
  switch (sample & CART_ROM3_WINDOW_MASK) {
    case CART_ROM3_TOS_HI_WINDOW:
      s_tos_hi = value;
      break;
    case CART_ROM3_TOS_LO_WINDOW:
      s_tos_lo = value;
      break;
    case CART_ROM3_HELLO_WINDOW:
      /* The ST reads the sentinel only once its VBL loop runs, well after
       * this read (userfw first waits for the IKBD's reset answer). */
      *((volatile uint32_t *)((uintptr_t)&__rom_in_ram_start__ +
                              CART_CMD_SENTINEL_OFFSET)) =
          cart_asM68kLong(CART_CMD_NOP);
      s_machine = value;
      s_tos_version = (uint16_t)((s_tos_hi << 8) | s_tos_lo);
      stSessionFeatures = 0;
      s_boot_pending = true;
      stSessionHellos++;
      DPRINTF("ST hello #%lu: machine 0x%02X, TOS %X.%02X\n",
              (unsigned long)stSessionHellos, (unsigned)s_machine,
              (unsigned)s_tos_hi, (unsigned)s_tos_lo);
      break;
    case CART_ROM3_ST_FEATURES_WINDOW:
      stSessionFeatures = value;
      DPRINTF("ST features 0x%02X\n", (unsigned)value);
      break;
    default:
      break;
  }
}

bool st_session_consume_boot(void) {
  bool booted = s_boot_pending;
  s_boot_pending = false;
  return booted;
}

uint8_t st_session_machine(void) { return s_machine; }

uint32_t st_session_hellos(void) { return stSessionHellos; }

uint16_t st_session_tos_version(void) { return s_tos_version; }

uint8_t st_session_features(void) { return (uint8_t)stSessionFeatures; }

void st_session_veto_boot(const char *reason) {
  volatile uint8_t *message =
      (volatile uint8_t *)((uintptr_t)&__rom_in_ram_start__ +
                           CART_BOOT_MESSAGE_OFFSET);
  /* The cart bus swaps the two bytes of each 16-bit word: the ST's byte at
   * an even address is the RP's byte at the odd one, and back. */
  size_t i = 0;
  for (; reason[i] != '\0' && i < CART_BOOT_MESSAGE_SIZE - 1; i++) {
    message[i ^ 1u] = (uint8_t)reason[i];
  }
  message[i ^ 1u] = 0;
  /* The status last, so the ST never prints a half-written message. */
  *((volatile uint16_t *)((uintptr_t)&__rom_in_ram_start__ +
                          CART_BOOT_STATUS_OFFSET)) = CART_BOOT_VETOED;
  DPRINTF("ST boot vetoed: %s\n", reason);
}

void st_session_allow_boot(void) {
  *((volatile uint16_t *)((uintptr_t)&__rom_in_ram_start__ +
                          CART_BOOT_STATUS_OFFSET)) = CART_BOOT_OK;
}

void st_session_return_to_booster(void) {
  /* As md-microfirmware-template leaves (the end of its emul_start()). An app
   * never writes the global settings: they are Booster's, and it makes itself
   * the app to start when it runs. */
  DPRINTF("Returning to Booster\n");
  /* The ST polls the sentinel once per VBL, then waits a couple of seconds
   * in its own RAM and cold-resets, by when Booster serves the cartridge.
   * Until the jump the DMA goes on answering it. */
  *((volatile uint32_t *)((uintptr_t)&__rom_in_ram_start__ +
                          CART_CMD_SENTINEL_OFFSET)) =
      cart_asM68kLong(CART_CMD_RESET);
  sleep_ms(SENTINEL_HOLD_MS);

  settings_put_integer(aconfig_getContext(), ACONFIG_PARAM_MODE,
                       APP_MODE_SETUP);
  settings_save(aconfig_getContext(), true);

  /* The one step that template does not need: it never starts core 1. Booster
   * does, and its start-up, which resets the PIO and the DMA, does not reset
   * core 1: left in fb_core1_loop it would take Booster's launch for a job,
   * and Booster would wait for ever. That is from reading the code, not
   * measured. md-oric noted a hang after a jump from its menu, but with core 1
   * running and a jump that did not mask the interrupts yet. */
  multicore_reset_core1();
  reset_jump_to_booster();
}
