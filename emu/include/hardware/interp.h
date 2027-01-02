/**
 * File: interp.h
 * Description: The RP2040 interpolator for EmuMD's host build: what the demos
 *              use of it, texture addressing. Each lane's result is its
 *              accumulator shifted right and masked; the full result is
 *              base[2] plus both, wide enough here for a host's pointer.
 */
#ifndef EMU_HARDWARE_INTERP_H
#define EMU_HARDWARE_INTERP_H

#include <stdint.h>

typedef struct {
  uint32_t shift;
  uint32_t mask;
} interp_config;

typedef struct {
  uint32_t accum[2];
  uintptr_t base[3];
  interp_config lane[2];
} emu_interp_t;

extern emu_interp_t emu_interp0;
#define interp0 (&emu_interp0)

static inline interp_config interp_default_config(void) {
  return (interp_config){0u, 0xFFFFFFFFu};
}

static inline void interp_config_set_shift(interp_config *c, uint32_t shift) {
  c->shift = shift;
}

static inline void interp_config_set_mask(interp_config *c, uint32_t lsb,
                                          uint32_t msb) {
  c->mask = (0xFFFFFFFFu >> (31u - msb)) & (0xFFFFFFFFu << lsb);
}

static inline void interp_set_config(emu_interp_t *interp, uint32_t lane,
                                     const interp_config *c) {
  interp->lane[lane] = *c;
}

static inline void interp_add_accumulator(emu_interp_t *interp, uint32_t lane,
                                          uint32_t value) {
  interp->accum[lane] += value;
}

static inline uintptr_t interp_peek_full_result(const emu_interp_t *interp) {
  return interp->base[2] +
         ((interp->accum[0] >> interp->lane[0].shift) & interp->lane[0].mask) +
         ((interp->accum[1] >> interp->lane[1].shift) & interp->lane[1].mask);
}

#endif
