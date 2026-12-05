/* Força versões antigas de símbolos da glibc para o whisper.cpp rodar em
   distros mais velhas que a máquina de build. Incluído via -include. */
#ifndef GLIBC_COMPAT_H
#define GLIBC_COMPAT_H
__asm__(".symver sqrtf,sqrtf@GLIBC_2.2.5");
__asm__(".symver __isoc23_strtol,strtol@GLIBC_2.2.5");
__asm__(".symver __isoc23_strtoul,strtoul@GLIBC_2.2.5");
__asm__(".symver __isoc23_strtoll,strtoll@GLIBC_2.2.5");
__asm__(".symver __isoc23_strtoull,strtoull@GLIBC_2.2.5");
__asm__(".symver __isoc23_sscanf,sscanf@GLIBC_2.2.5");
#endif
