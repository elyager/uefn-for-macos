/* Madeira's iOS instrumentation has no producer in the macOS Wine process.
 * Keep those optional counters disabled; rendering still uses its real bridge.
 */
#include <stdint.h>

int ios_frame_stats_on;
volatile int ios_exc_msg_count;
volatile int ios_srv_wait_count, ios_srv_wait_timeouts, ios_srv_req_count;
volatile long long ios_srv_wait_us, ios_srv_wait_req_us;
volatile uint64_t ios_xp_pe_block, ios_xp_pe_len;

void ios_frame_game_tick(void) {}
void ios_frame_encode_present(int skipped) { (void)skipped; }
void ios_frame_drawable_wait(unsigned long long ns) { (void)ns; }
void ios_frame_gpu(unsigned long long ns, unsigned long long inflight) {
    (void)ns; (void)inflight;
}
void ios_frame_note_display(int panel_hz, int intent_hz, int mode) {
    (void)panel_hz; (void)intent_hz; (void)mode;
}
void ios_frame_limiter(unsigned long long ns) { (void)ns; }
void ios_frame_pass(unsigned kind, unsigned loads, unsigned stores, unsigned clears) {
    (void)kind; (void)loads; (void)stores; (void)clears;
}
void ios_xp_set_role(int role, uint64_t thread) { (void)role; (void)thread; }
