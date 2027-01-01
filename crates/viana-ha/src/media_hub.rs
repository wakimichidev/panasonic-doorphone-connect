//! Daemon-wide shared state that bridges `run_monitor` (which owns the
//! base-side RTP sockets) with the HTTP API endpoints (which serve media
//! to HA + accept mic input from HA).
//!
//! Created once at daemon startup; cloned (via Arc) into both run_monitor
//! and the HTTP server's ApiState.
//!
//! What lives here:
//!   * Broadcast channels for inbound media (PCM audio samples from base,
//!     raw H264 NALU bytes from base) — multi-consumer; HTTP stream
//!     handlers attach as receivers
//!   * Talker state — per-talker mic input ring buffers, fed by
//!     POST /stream/audio/in, drained by the 20ms mixer tick that runs
//!     inside run_monitor
//!   * Outbound RTP context — set when monitor session active, holds the
//!     UDP socket + base audio addr that the mixer ships PCMA frames to
//!   * Monitor phase atomic — 0=idle, 1=preview (rx only), 2=talking
//!     (rx + at least one talker active). HTTP /state reads this.

use std::collections::VecDeque;
use std::net::SocketAddr;
use std::sync::atomic::{AtomicU32, AtomicU8, Ordering};
use std::sync::Arc;
use std::time::Instant;

use tokio::net::UdpSocket;
use tokio::sync::{broadcast, Mutex};
use uuid::Uuid;

/// 8 kHz sample rate, 20 ms RTP frame = 160 samples.
pub const SAMPLES_PER_FRAME: usize = 160;

/// Per-talker buffer holds up to 200 ms of PCM (10× frame interval) so the
/// mixer can pull a full frame even with bursty HA input.
pub const TALKER_BUFFER_SAMPLES: usize = SAMPLES_PER_FRAME * 10;

/// Drop a talker after this many milliseconds of mic silence with no
/// explicit /control/hangup. Prevents a crashed client from holding a
/// slot indefinitely.
pub const TALKER_IDLE_TIMEOUT_MS: u64 = 10_000;

/// Monitor lifecycle phase. Reported on /state and via SSE
/// `monitor.started` / `monitor.ended`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum MonitorPhase {
    Idle = 0,
    Preview = 1,
    Talking = 2,
}

impl MonitorPhase {
    pub fn from_u8(v: u8) -> Self {
        match v {
            1 => Self::Preview,
            2 => Self::Talking,
            _ => Self::Idle,
        }
    }
}

/// Per-talker mic-input ring buffer + bookkeeping.
pub struct TalkerSlot {
    pub source: String,
    pub buffer: VecDeque<i16>,
    pub last_chunk_at: Instant,
}

/// Outbound audio context — populated by run_monitor when a session
/// starts, cleared when it ends. The mixer task pulls this Arc to know
/// where to send.
pub struct OutboundAudio {
    pub sock: Arc<UdpSocket>,
    pub base_audio_addr: SocketAddr,
    /// PCMA payload type; almost always 8 (G.711 a-law).
    pub payload_type: u8,
    /// SSRC to use on outbound packets. Match the inbound-flow SSRC if
    /// the base correlates per-flow; for now matches the keepalive const.
    pub ssrc: u32,
    /// Per-call XOR key (8 bytes) — same one used to decrypt inbound,
    /// applied symmetrically on outbound from offset 12.
    pub xor_data: [u8; 8],
}

/// Mutable shared state. Most accesses are infrequent (talker
/// add/remove, monitor start/stop) so a single Mutex is fine. Audio
/// samples flow through the broadcast channels which don't need this
/// lock at all.
pub struct HubState {
    pub talkers: std::collections::HashMap<Uuid, TalkerSlot>,
    pub outbound: Option<Arc<OutboundAudio>>,
    /// Set true while monitor session is in `Preview` or `Talking`. Used
    /// by run_monitor to suppress its idle-teardown timer when a HA
    /// stream consumer is attached.
    pub stream_consumers: usize,
    /// Until then a stream that attaches does not open the camera by itself.
    pub reopen_held_until: Option<Instant>,
}

const REOPEN_HOLD: std::time::Duration = std::time::Duration::from_secs(30);

impl HubState {
    fn reopen_held(&self) -> bool {
        self.reopen_held_until.is_some_and(|t| Instant::now() < t)
    }

    /// Count a new stream. True when it has to open the camera.
    pub fn attach_consumer(&mut self) -> bool {
        let open = self.stream_consumers == 0 && self.outbound.is_none() && !self.reopen_held();
        self.stream_consumers += 1;
        open
    }

    fn new() -> Self {
        Self {
            talkers: std::collections::HashMap::new(),
            outbound: None,
            stream_consumers: 0,
            reopen_held_until: None,
        }
    }
}

pub struct MediaHub {
    /// Decoded PCM samples from base (post-XOR, post-PCMA-decode). 8 kHz
    /// mono i16. Each broadcast item is one 20 ms frame (160 samples).
    pub audio_in_tx: broadcast::Sender<Arc<Vec<i16>>>,
    /// Raw H264 NALU bytes from base (post-XOR, with the 12-byte RTP
    /// header stripped). Each broadcast item is one RTP-packet payload;
    /// the consumer is responsible for NALU framing / SPS/PPS handling.
    pub video_in_tx: broadcast::Sender<Arc<Vec<u8>>>,
    /// Mutable shared state. See `HubState`.
    pub state: Mutex<HubState>,
    /// 0=idle, 1=preview, 2=talking. Read with relaxed ordering.
    phase: AtomicU8,
    /// Door shown when a viewer opens the camera while nothing rings.
    selected_door: AtomicU32,
}

impl MediaHub {
    pub fn new() -> Arc<Self> {
        Arc::new(Self {
            audio_in_tx: broadcast::channel(64).0,
            video_in_tx: broadcast::channel(256).0,
            state: Mutex::new(HubState::new()),
            phase: AtomicU8::new(MonitorPhase::Idle as u8),
            selected_door: AtomicU32::new(1),
        })
    }

    /// Home Assistant retries a lost stream on its own for about 30 s after the
    /// last viewer left. Do not take the camera for that; see `release_reopen`.
    pub async fn hold_reopen(&self) {
        self.state.lock().await.reopen_held_until = Some(Instant::now() + REOPEN_HOLD);
    }

    /// Someone asked for the camera. True when a stream is already waiting for
    /// it, so the caller has to open it.
    pub async fn release_reopen(&self) -> bool {
        let mut s = self.state.lock().await;
        let held = s.reopen_held();
        s.reopen_held_until = None;
        held && s.stream_consumers > 0 && s.outbound.is_none()
    }

    pub fn phase(&self) -> MonitorPhase {
        MonitorPhase::from_u8(self.phase.load(Ordering::Relaxed))
    }

    pub fn selected_door(&self) -> u32 {
        self.selected_door.load(Ordering::Relaxed)
    }

    pub fn set_selected_door(&self, door_no: u32) {
        self.selected_door.store(door_no, Ordering::Relaxed);
    }

    pub fn set_phase(&self, phase: MonitorPhase) {
        self.phase.store(phase as u8, Ordering::Relaxed);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn a_retry_after_a_call_waits_for_someone_to_ask() {
        let hub = MediaHub::new();
        assert!(hub.state.lock().await.attach_consumer(), "first viewer opens the camera");
        assert!(!hub.state.lock().await.attach_consumer(), "the second one shares it");
        hub.state.lock().await.stream_consumers = 0;

        hub.hold_reopen().await;
        assert!(!hub.state.lock().await.attach_consumer(), "a retry does not");
        assert!(hub.release_reopen().await, "a tap opens it for the waiting stream");
        assert!(!hub.release_reopen().await, "only once");

        hub.hold_reopen().await;
        hub.state.lock().await.stream_consumers = 0;
        assert!(!hub.release_reopen().await, "nobody is waiting");
        assert!(hub.state.lock().await.attach_consumer(), "the next viewer opens it again");

        hub.state.lock().await.stream_consumers = 0;
        hub.state.lock().await.reopen_held_until = Some(Instant::now());
        assert!(hub.state.lock().await.attach_consumer(), "the hold runs out");
    }
}
