org 0x7C00

start:
    mov si, msg
    mov ah, 0x0E          ; BIOS teletype function (set once; AL changes per char)

print_loop:
    mov al, [si]          ; load next character into AL only
    cmp al, 0              ; check for null terminator
    je done
    int 0x10               ; print AL via BIOS teletype
    inc si
    jmp print_loop

done:
    hlt

msg:
    db "Hi!", 0
