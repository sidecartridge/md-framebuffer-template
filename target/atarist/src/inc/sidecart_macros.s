; SidecarTridge Multi-device macros for the shared SidecarTridge library

; Macros

_sysbase            equ $4f2    ; TOS's header, or its copy of it in RAM
_p_cookies          equ $5a0    ; pointer to the system Cookie-Jar; before TOS 1.06 it
                                ; keeps what an old program left, also after a reset
TOS_WITH_COOKIES    equ $0106   ; the first TOS version with a jar

; Find a cookie in the system Cookie-Jar. Supervisor mode only: it reads
; _p_cookies, and only when TOS has a jar.
; /1 : The cookie's name, e.g. '_SND'
; /2 : A data register to scan with (its value is lost)
; /3 : Where to go (a short branch) when there is no jar or no such cookie
; Found: A0 points to the cookie's value
find_cookie         macro
                    movea.l _sysbase.w, a0
                    cmpi.w  #TOS_WITH_COOKIES, 2(a0)
                    blo.s   \3
                    move.l  _p_cookies.w, \2
                    beq.s   \3
                    movea.l \2, a0
.\@next_cookie:
                    move.l  (a0)+, \2
                    beq.s   \3                           ; end of the jar
                    cmpi.l  #\1, \2
                    beq.s   .\@found_cookie
                    addq.w  #4, a0                       ; skip its value
                    bra.s   .\@next_cookie
.\@found_cookie:
                    endm

; Send a synchronous command to the Multi-device passing arguments in the Dx registers
; /1 : The command code
; /2 : The payload size (even number always)
send_sync           macro
                    move.w #CMD_RETRIES_COUNT, d7        ; Set the number of retries
.\@send_sync_retry:
                    movem.l d1-d7, -(sp)                 ; Save the registers
                    moveq.l #\2, d1                      ; Set the payload size of the command
                    move.w #\1,d0                        ; Command code
                    bsr send_sync_command_to_sidecart    ; Send the command to the Multi-device
                    movem.l (sp)+, d1-d7                 ; Restore the registers
                    tst.w d0                             ; Check the result of the command
                    beq.s .\@send_sync_ok                  ; If the command was ok, exit
                    dbf d7, .\@send_sync_retry           ; If the command failed, retry
.\@send_sync_ok:
                    endm    

; Send a synchronous write command to the Multi-device passing arguments in the D3-D5 registers
; A4 address of the buffer to send
; /1 : The command code
; /2 : The buffer size to send in bytes (will be rounded to the next word)
send_write_sync     macro
                    move.w #CMD_RETRIES_COUNT, d6        ; Set the number of retries
.\@send_write_sync_retry:
                    movem.l d1-d6/a4, -(sp)                 ; Save the registers
                    move.w #\1,d0                           ; Command code
                    move.l #\2,d6                           ; Number of bytes to send
                    bsr send_sync_write_command_to_sidecart ; Send the command to the Multi-device
                    movem.l (sp)+, d1-d6/a4                 ; Restore the registers
                    tst.w d0                                ; Check the result of the command
                    beq.s .\@send_write_sync_ok             ; If the command was ok, exit
                    dbf d6, .\@send_write_sync_retry        ; If the command failed, retry
.\@send_write_sync_ok:
                    endm    

; Wait for second (aprox 50 VBlanks)
wait_sec                macro
                        move.l d7, -(sp)                    ; Save the number counter reg
                        move.w #50, d7                      ; Loop to wait a second (aprox 50 VBlanks)
.\@wait_sec_loop:
                        move.w 	#37,-(sp)                   ; Wait for the VBlank. Add a delay
                        trap 	#14
                        addq.l 	#2,sp
                        dbf d7, .\@wait_sec_loop
                        move.l (sp)+, d7                    ; Restore the number counter reg
                        endm

; Wait for second (aprox 50 VBlanks) and cancel if a key is pressed
wait_sec_or_key_press   macro
                        move.l d7, -(sp)                    ; Save the number counter reg
                        move.w #50, d7                      ; Loop to wait a second (aprox 50 VBlanks)
.\@wait_sec_key_loop:
                        move.w  #$ff,-(sp)
                        move.w  #Crawio,-(sp)               ; Check if a key is pressed
                        trap    #1
                        addq.l  #4,sp
                        tst.l   d0                          ; Returns 0 in the register if no key is pressed
                        bne.s   .\@wait_sec_key_loop_exit   ; If no key is pressed, continue waiting
                        move.w 	#37,-(sp)                   ; Wait for the VBlank. Add a delay
                        trap 	#14
                        addq.l 	#2,sp
                        dbf d7, .\@wait_sec_key_loop
                        clr.l   d0                          ; Clear the register because no key was pressed
.\@wait_sec_key_loop_exit:
                        move.l (sp)+, d7                    ; Restore the number counter reg
                        endm

