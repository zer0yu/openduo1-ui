//! A low-overhead trace of a touch on its way to the panel.
//!
//! The compositor's input-to-visible path is timed at the points the
//! touch-ux work package names T0 to T7: the touch event itself (with the
//! libinput/kernel event time it carries), the hit test and client delivery,
//! the gesture decision, the frame built and queued for the panel, and the
//! kernel's page-flip timestamp. Everything is in one clock domain:
//! CLOCK_MONOTONIC microseconds since boot, the same clock the kernel's DRM
//! flip timestamps use. The libinput event time (`libinput_ms`) is recorded
//! alongside, never mixed into arithmetic with the monotonic stamps: the
//! analysis compares the two to verify they share a domain on this device.
//!
//! Overhead: touch events are rare and always recorded. Render and flip
//! events are recorded only while a touch interaction is being followed
//! (within [`HOT`] of the last touch event), so an idle or busy desktop with
//! nobody touching it pays nothing but a clock comparison per frame. No I/O,
//! no allocation beyond the ring's capacity, no logging on the hot path: the
//! events are read back over the control socket (`duoctl get_touch_trace`)
//! after the measured interaction.

use std::collections::VecDeque;
use std::time::Duration;

use serde::{Deserialize, Serialize};

/// The ring's capacity: at 120 flips a second across two panels under a
/// finger, 2048 events cover over 15 seconds of continuous interaction.
pub const CAP: usize = 2048;

/// How long after the last touch event render and flip events are still
/// recorded: the longest a frame should need to reach the panel, times
/// plenty.
pub const HOT: Duration = Duration::from_millis(1500);

/// One recorded event, with its monotonic timestamp in microseconds.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Mark {
    /// CLOCK_MONOTONIC microseconds at the moment the event was recorded
    /// (the same clock the kernel's page-flip timestamps use).
    pub us: u64,
    /// What happened.
    pub ev: Ev,
}

/// A point on the input-to-visible path.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "ev", rename_all = "snake_case")]
pub enum Ev {
    /// T0/T1/T2: a touch point went down. `libinput_ms` is the event time
    /// the input event carried (the kernel's input timestamp as libinput
    /// hands it up), kept for domain verification only.
    Down {
        /// The panel the touch device is mapped to.
        out: String,
        /// The touch slot.
        slot: u32,
        /// The event's own timestamp in milliseconds, never mixed with `us`.
        libinput_ms: u32,
    },
    /// The touch point lifted. `x`, `y` are the point's last position in
    /// the global logical space (the compositor's own transform result,
    /// exactly what hit testing saw), rounded to 0.1 logical px.
    Up {
        /// The panel.
        out: String,
        /// The touch slot.
        slot: u32,
        /// The event's own timestamp in milliseconds.
        libinput_ms: u32,
        /// Last position, global logical.
        x: f64,
        /// Last position, global logical.
        y: f64,
    },
    /// The touch point was cancelled (a device cancel, or the panel going
    /// dark under the finger).
    Cancel {
        /// The panel.
        out: String,
        /// The touch slot.
        slot: u32,
    },
    /// T3: a gesture decision committed (`what` names it, e.g.
    /// `bottom:long`, `right:back`, `bottom:hold`).
    Decide {
        /// The panel.
        out: String,
        /// What was decided.
        what: String,
    },
    /// T3/T4: the hit test, focus update and client delivery of a touch
    /// down finished, in `dur_us` microseconds.
    Deliver {
        /// The panel.
        out: String,
        /// The touch slot.
        slot: u32,
        /// How long the hit test, focus update and delivery took.
        dur_us: u64,
    },
    /// T5/T6: a frame for the panel was built, rendered and handed to the
    /// DRM queue (the queueing itself is the atomic commit submission).
    Render {
        /// The panel.
        out: String,
        /// The whole render pass (build + draw + commit submission).
        total_us: u64,
        /// Building the scene's elements.
        build_us: u64,
        /// DrmCompositor::render_frame.
        draw_us: u64,
        /// The display was busy; the frame goes again later.
        busy: bool,
    },
    /// T7: the kernel reported a page flip on the panel. `kernel_us` is the
    /// kernel's own monotonic timestamp of the flip when the driver
    /// supplies one (else the receipt time), in the same clock domain.
    Flip {
        /// The panel.
        out: String,
        /// The vblank sequence number.
        seq: u32,
        /// The kernel's flip timestamp, CLOCK_MONOTONIC microseconds.
        kernel_us: u64,
    },
}

/// The ring of events. Written on the compositor's single main loop, so no
/// locking.
#[derive(Debug)]
pub struct TouchTrace {
    events: VecDeque<Mark>,
    hot_until: Duration,
}

impl Default for TouchTrace {
    fn default() -> Self {
        TouchTrace { events: VecDeque::with_capacity(CAP), hot_until: Duration::ZERO }
    }
}

impl TouchTrace {
    fn push(&mut self, ev: Ev, at: Duration) {
        if self.events.len() >= CAP {
            self.events.pop_front();
        }
        self.events.push_back(Mark { us: at.as_micros() as u64, ev });
    }

    /// A touch event: always recorded, and it keeps render/flip recording
    /// hot for [`HOT`] after it.
    pub fn touch(&mut self, ev: Ev) {
        let now = crate::turnlog::monotonic_now();
        self.hot_until = now + HOT;
        self.push(ev, now);
    }

    /// A render or flip event: recorded only while a touch interaction is
    /// being followed (zero cost, one clock read, when nobody is touching).
    pub fn frame(&mut self, ev: Ev) {
        let now = crate::turnlog::monotonic_now();
        if now < self.hot_until {
            self.push(ev, now);
        }
    }

    /// A flip with the kernel's own timestamp: recorded only while hot,
    /// like [`TouchTrace::frame`].
    pub fn flip(&mut self, out: &str, seq: u32, kernel_at: Duration) {
        if crate::turnlog::monotonic_now() < self.hot_until {
            self.push(
                Ev::Flip { out: out.to_owned(), seq, kernel_us: kernel_at.as_micros() as u64 },
                kernel_at,
            );
        }
    }

    /// The recorded events, oldest first.
    pub fn events(&self) -> &VecDeque<Mark> {
        &self.events
    }

    /// Drop everything recorded (before a measurement run).
    pub fn clear(&mut self) {
        self.events.clear();
    }

    /// Whether render/flip events are currently recorded.
    #[cfg(test)]
    pub fn hot(&self) -> bool {
        crate::turnlog::monotonic_now() < self.hot_until
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn down(out: &str) -> Ev {
        Ev::Down { out: out.to_owned(), slot: 0, libinput_ms: 1000 }
    }

    #[test]
    fn touches_are_kept_in_order() {
        let mut trace = TouchTrace::default();
        trace.touch(down("DSI-1"));
        trace.touch(down("DSI-2"));
        let events: Vec<_> = trace.events().iter().collect();
        assert_eq!(events.len(), 2);
        assert!(events[0].us <= events[1].us);
    }

    #[test]
    fn touch_events_make_the_trace_hot() {
        let mut trace = TouchTrace::default();
        assert!(!trace.hot());
        trace.touch(down("DSI-1"));
        assert!(trace.hot());
        trace.frame(Ev::Render {
            out: "DSI-1".to_owned(),
            total_us: 1,
            build_us: 1,
            draw_us: 1,
            busy: false,
        });
        assert_eq!(trace.events().len(), 2);
    }

    #[test]
    fn frame_events_cold_are_dropped() {
        let mut trace = TouchTrace::default();
        trace.frame(Ev::Render {
            out: "DSI-1".to_owned(),
            total_us: 1,
            build_us: 1,
            draw_us: 1,
            busy: false,
        });
        assert!(trace.events().is_empty());
    }

    #[test]
    fn flips_carry_the_kernel_time() {
        let mut trace = TouchTrace::default();
        trace.touch(down("DSI-1"));
        let kernel_at = crate::turnlog::monotonic_now();
        trace.flip("DSI-1", 42, kernel_at);
        match &trace.events().back().unwrap().ev {
            Ev::Flip { out, seq, kernel_us } => {
                assert_eq!(out, "DSI-1");
                assert_eq!(*seq, 42);
                assert_eq!(*kernel_us, kernel_at.as_micros() as u64);
            }
            other => panic!("not a flip: {other:?}"),
        }
    }

    #[test]
    fn the_ring_overwrites_the_oldest() {
        let mut trace = TouchTrace::default();
        trace.touch(down("DSI-1")); // makes it hot so frames record
        for i in 0..CAP + 10 {
            trace.frame(Ev::Flip { out: "DSI-1".to_owned(), seq: i as u32, kernel_us: i as u64 });
        }
        assert_eq!(trace.events().len(), CAP);
        // The oldest flip in the ring is the 11th one pushed (the first 10
        // plus the touch event fell off).
        let first_flip = trace
            .events()
            .iter()
            .filter_map(|m| match m.ev {
                Ev::Flip { seq, .. } => Some(seq),
                _ => None,
            })
            .next()
            .unwrap();
        assert_eq!(first_flip, 10);
    }

    #[test]
    fn clear_empties_the_ring() {
        let mut trace = TouchTrace::default();
        trace.touch(down("DSI-1"));
        trace.clear();
        assert!(trace.events().is_empty());
    }

    #[test]
    fn events_serialize_as_json() {
        let mut trace = TouchTrace::default();
        trace.touch(down("DSI-1"));
        let value = serde_json::to_value(trace.events()).unwrap();
        let first = &value[0];
        assert_eq!(first["ev"]["ev"], "down");
        assert_eq!(first["ev"]["out"], "DSI-1");
        assert!(first["us"].as_u64().unwrap() > 0);
    }
}
