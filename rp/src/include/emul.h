/**
 * File: emul.h
 * Author: Diego Parrilla Santamaría
 * Date: January 20205, February 2026
 * Copyright: 2025-2026 - GOODDATA LABS SL
 * Description: Header for the ROM emulator core and setup features
 */

#ifndef EMUL_H
#define EMUL_H

/**
 * @brief
 *
 * Starts the app and does not return until it leaves. Copies the cartridge
 * image to RAM and starts serving it to the ST, then brings up the
 * framebuffer, the audio, the SD card and the demo menu, and runs the main
 * loop: the ST's signals, the keys, the SELECT button and the picture.
 */
void emul_start();

#endif  // EMUL_H
