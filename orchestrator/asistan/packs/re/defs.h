/* Hex-Rays pseudocode'unu gcc ile derlemek için tipler ve makrolar (asistan RE paketi, sandbox içinde).
 * IDA'nın kendi defs.h'ı Hex-Rays SDK'sının parçası; bu dosya aynı adları kendi tanımlarıyla verir.
 * Kurallar: _BYTE/_WORD/_DWORD/_QWORD işaretsiz; __intN işaretli; rotasyonlar maskeli (0 kaydırma güvenli);
 * BYTEn/WORDn little-endian (x86). tests/test_core.py bunları bilinen değerlerle sınar. */
#ifndef STARFRUIT_DEFS_H
#define STARFRUIT_DEFS_H
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

/* typedef değil #define: Hex-Rays `unsigned __int8` yazıyor, typedef'e `unsigned` eklenemez */
#define __int8 char
#define __int16 short
#define __int32 int
#define __int64 long long
typedef uint8_t _BYTE;
typedef uint16_t _WORD;
typedef uint32_t _DWORD;
typedef uint64_t _QWORD;
typedef uint8_t _BOOL1;
typedef uint32_t _BOOL4;
typedef uint8_t BYTE;
typedef uint16_t WORD;
typedef uint32_t DWORD;
typedef uint64_t QWORD;
typedef int32_t BOOL;
typedef uint32_t UINT;
typedef int32_t LONG;
typedef uint32_t ULONG;
typedef int8_t CHAR;
typedef char *LPSTR;
typedef const char *LPCSTR;
typedef void *LPVOID;
typedef uint64_t ULONGLONG;
typedef int64_t LONGLONG;
typedef uintptr_t ULONG_PTR;
typedef intptr_t LONG_PTR;
typedef size_t SIZE_T;
typedef uint8_t _UNKNOWN;
typedef uint8_t _OWORD[16];

#define __fastcall
#define __cdecl
#define __stdcall
#define __thiscall
#define __usercall
#define __userpurge
#define __noreturn
#define __spoils(x)
#define __hidden
#define __return_ptr
#define __struct_ptr
#define __shifted(t, d)
#define __ptr32
#define __ptr64
#define WINAPI
#define CALLBACK
#define TRUE 1
#define FALSE 0

/* Parçalar (little-endian) */
#define LOBYTE(x)   (*((_BYTE *)&(x)))
#define LOWORD(x)   (*((_WORD *)&(x)))
#define LODWORD(x)  (*((_DWORD *)&(x)))
#define HIBYTE(x)   (*((_BYTE *)&(x) + sizeof(x) - 1))
#define HIWORD(x)   (*((_WORD *)&(x) + sizeof(x) / 2 - 1))
#define HIDWORD(x)  (*((_DWORD *)&(x) + 1))
#define BYTEn(x, n) (*((_BYTE *)&(x) + (n)))
#define WORDn(x, n) (*((_WORD *)&(x) + (n)))
#define BYTE1(x) BYTEn(x, 1)
#define BYTE2(x) BYTEn(x, 2)
#define BYTE3(x) BYTEn(x, 3)
#define BYTE4(x) BYTEn(x, 4)
#define BYTE5(x) BYTEn(x, 5)
#define BYTE6(x) BYTEn(x, 6)
#define BYTE7(x) BYTEn(x, 7)
#define WORD1(x) WORDn(x, 1)
#define WORD2(x) WORDn(x, 2)
#define WORD3(x) WORDn(x, 3)
#define SLOBYTE(x)  (*((int8_t *)&(x)))
#define SLOWORD(x)  (*((int16_t *)&(x)))
#define SLODWORD(x) (*((int32_t *)&(x)))
#define SHIBYTE(x)  (*((int8_t *)&(x) + sizeof(x) - 1))
#define SHIWORD(x)  (*((int16_t *)&(x) + sizeof(x) / 2 - 1))
#define SHIDWORD(x) (*((int32_t *)&(x) + 1))
#define __PAIR64__(high, low) (((uint64_t)(uint32_t)(high) << 32) | (uint32_t)(low))
#define __SPAIR64__(high, low) ((int64_t)__PAIR64__(high, low))

/* Rotasyonlar: kaydırma bit genişliğine göre maskelenir, 0 kaydırmada tanımsız davranış yok. */
static inline uint8_t  __ROL1__(uint8_t v, int c)  { c &= 7;  return c ? (uint8_t)((v << c) | (v >> (8 - c))) : v; }
static inline uint16_t __ROL2__(uint16_t v, int c) { c &= 15; return c ? (uint16_t)((v << c) | (v >> (16 - c))) : v; }
static inline uint32_t __ROL4__(uint32_t v, int c) { c &= 31; return c ? (v << c) | (v >> (32 - c)) : v; }
static inline uint64_t __ROL8__(uint64_t v, int c) { c &= 63; return c ? (v << c) | (v >> (64 - c)) : v; }
static inline uint8_t  __ROR1__(uint8_t v, int c)  { return __ROL1__(v, (8 - (c & 7)) & 7); }
static inline uint16_t __ROR2__(uint16_t v, int c) { return __ROL2__(v, (16 - (c & 15)) & 15); }
static inline uint32_t __ROR4__(uint32_t v, int c) { return __ROL4__(v, (32 - (c & 31)) & 31); }
static inline uint64_t __ROR8__(uint64_t v, int c) { return __ROL8__(v, (64 - (c & 63)) & 63); }
#define _rotl(v, c)   __ROL4__((uint32_t)(v), (c))
#define _rotr(v, c)   __ROR4__((uint32_t)(v), (c))
#define _rotl8(v, c)  __ROL1__((uint8_t)(v), (c))
#define _rotr8(v, c)  __ROR1__((uint8_t)(v), (c))
#define _rotl64(v, c) __ROL8__((uint64_t)(v), (c))
#define _rotr64(v, c) __ROR8__((uint64_t)(v), (c))
#define _byteswap_ulong(x)  __builtin_bswap32((uint32_t)(x))
#define _byteswap_ushort(x) __builtin_bswap16((uint16_t)(x))
#define _byteswap_uint64(x) __builtin_bswap64((uint64_t)(x))

/* Hex-Rays'in bayrak yardımcıları */
#define __CFADD__(x, y) ((__typeof__(x))((x) + (y)) < (x))
#define __CFSUB__(x, y) ((x) < (y))

/* Çıktı yardımcısı: n baytı hem metin hem hex olarak yazdır (sonlandırıcısız tamponlar için). */
static inline void dump(const void *p, int n) {
    const unsigned char *b = (const unsigned char *)p;
    printf("text: ");
    for (int i = 0; i < n; i++) putchar(b[i] >= 32 && b[i] < 127 ? b[i] : '.');
    printf("\nhex: ");
    for (int i = 0; i < n; i++) printf("%02x", b[i]);
    printf("\n");
}
#endif
