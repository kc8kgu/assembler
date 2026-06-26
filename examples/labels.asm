org 0x7C00

start:
    mov ax, 0x0E41        ; AL='A'
    int 0x10
    jmp loop              ; forward reference

loop:
    mov ax, 0x0E42        ; AL='B'
    int 0x10
    jmp start             ; backward reference

msg:
    mov bx, msg           ; load a label's address
    hlt
