/* Small Windows x64 workloads. Expected results are independent of FEX. */
#include <windows.h>
#include <immintrin.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #x); return 1; } } while (0)

static int instructions(void)
{
    CHECK(IsProcessorFeaturePresent(PF_SSE4_2_INSTRUCTIONS_AVAILABLE));
    volatile uint64_t input = UINT64_C(0x0123456789abcdef);
    CHECK(_mm_crc32_u64(0, input) == UINT64_C(0xe9986aa9));
    volatile uint32_t a[4] = {1, 17, 0x7fffffff, 0xffffffff};
    __m128i v = _mm_loadu_si128((const __m128i *)(const void *)a);
    __m128i add = _mm_set1_epi32(3);
    /* Force these guest instructions to execute; otherwise the optimizer
     * can simplify the arithmetic and shuffle into a comparison of inputs. */
    __asm__ volatile("paddd %1, %0\n\tpshufd $0x1b, %0, %0"
                     : "+x"(v) : "xm"(add));
    uint32_t result[4];
    _mm_storeu_si128((__m128i *)(void *)result, v);
    CHECK(result[0] == 2 && result[1] == 0x80000002 && result[2] == 20 && result[3] == 4);
    volatile uint64_t divisor = 97;
    uint64_t quotient = input / divisor, remainder = input % divisor;
    CHECK(quotient == UINT64_C(845211641407081) && remainder == 38);
    volatile double x = 1.25, y = 8.0;
    CHECK(x * y + 0.5 == 10.5);
    puts("PASS cpu-instructions");
    return 0;
}

static volatile LONG counter;
static DWORD WINAPI worker(void *unused)
{
    (void)unused;
    for (unsigned i = 0; i < 10000; ++i) InterlockedIncrement(&counter);
    return 0;
}

static int threading(void)
{
    HANDLE threads[4];
    for (unsigned i = 0; i < 4; ++i) {
        threads[i] = CreateThread(NULL, 0, worker, NULL, 0, NULL);
        CHECK(threads[i] != NULL);
    }
    CHECK(WaitForMultipleObjects(4, threads, TRUE, 10000) == WAIT_OBJECT_0);
    CHECK(counter == 40000);
    for (unsigned i = 0; i < 4; ++i) {
        DWORD code = 1;
        CHECK(GetExitCodeThread(threads[i], &code) && code == 0);
        CloseHandle(threads[i]);
    }
    HANDLE event = CreateEventW(NULL, FALSE, FALSE, NULL);
    CHECK(event != NULL && SetEvent(event));
    CHECK(WaitForSingleObject(event, 1000) == WAIT_OBJECT_0);
    CHECK(WaitForSingleObject(event, 0) == WAIT_TIMEOUT);
    CloseHandle(event);
    puts("PASS cpu-threading");
    return 0;
}

static int exceptions(void)
{
    volatile int finalized = 0, caught = 0;
    __try {
        __try {
            RaiseException(0xe0421234, 0, 0, NULL);
        } __finally {
            finalized = 1;
        }
    } __except (GetExceptionCode() == 0xe0421234 ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        caught = 1;
    }
    CHECK(finalized == 1 && caught == 1);
    puts("PASS cpu-exceptions");
    return 0;
}

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "cpu-instructions")) return instructions();
    if (!strcmp(argv[1], "cpu-threading")) return threading();
    if (!strcmp(argv[1], "cpu-exceptions")) return exceptions();
    return 2;
}
