org 0x7C00

; Print "Hello" by printing multiple chars
mov ax, 0x0E48      ; 'H'
int 0x10

mov ax, 0x0E65      ; 'e'
int 0x10

mov ax, 0x0E6C      ; 'l'
int 0x10

mov ax, 0x0E6C      ; 'l'
int 0x10

mov ax, 0x0E6F      ; 'o'
int 0x10

; Jump to infinite loop
jmp 0x7C1C

hlt
