org 0x7C00

start:
    mov bx, msg           ; load address of our string
    jmp done              ; skip over the data bytes

msg:
    db "Hi!", 0x0A, 0      ; string literal + newline + null terminator

done:
    hlt
