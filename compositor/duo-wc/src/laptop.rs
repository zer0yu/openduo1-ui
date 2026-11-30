//! Laptop mode, the pure part: which panel is which, when it turns on by
//! itself, the keyboard panel's keys and touchpad, the modifier keys.
//!
//! Laptop mode needs no external display. One panel is a desk (windows
//! float there with their own title bars, a taskbar, a pointer: the same
//! desk as an external display's, [`crate::desk`]); the other panel is the
//! laptop's lower half: a full keyboard and a touchpad, drawn and read by
//! duo-wc ([`crate::laptopmode`]). Never "DeX": that is Samsung's name.
//!
//! - **Which panel is the keyboard** ([`panels`]): the lower one when both
//!   panels are turned alike to landscape (duo-posed turns them together;
//!   90 degrees puts DSI-1 on top of DSI-2, 270 DSI-2 on top: the lower one
//!   is the one lying on the table in the laptop posture), else the user's
//!   choice (`laptop_keys`, DSI-2 by default).
//! - **By itself** ([`Auto`], `laptop_auto`, off by default): duo-posed's
//!   posture `compose` (Microsoft's own laptop posture: one half flat, the
//!   other up, landscape) turns it on; leaving the posture turns it off
//!   again, but only if the posture had turned it on. Turned off by hand in
//!   the posture, it stays off until the posture is left.
//! - **The keyboard** ([`rows`], [`layout`]): six rows of a laptop's keys
//!   by their place (evdev codes): Esc, F1-F12, Home, End, Del and the key
//!   that ends laptop mode (held) on top, then the keyboard of the layout in
//!   force, as on a physical one: an ISO board (the key left of Z, a tall
//!   Enter) when the layout has a key of its own there (German), else ANSI
//!   (US). What a character key shows comes from the seat's own keymap
//!   ([`group_keys`]: its symbol plain, with Shift and with AltGr), so
//!   every layout gets its own arrangement; its keys go into the seat
//!   unchanged (xkb does the rest, dead keys too). With more than one
//!   layout configured the strip's left cell ([`Kind::Menu`]) shows the
//!   layout in force and opens a list of layouts ([`menu`]); with one it
//!   is not drawn at all — one layout needs no selector. Landscape: the
//!   keys along the hinge, the touchpad below them; portrait: the keys at
//!   the bottom, the touchpad above. A key is hit by its cell (the gaps
//!   between the keys belong to the nearest key).
//! - **Modifiers** ([`Mods`]): held with another key as on a keyboard; a
//!   modifier tapped on its own stays down for the next key (latched), a
//!   second tap lets it go.

use std::collections::HashMap;

use serde::Serialize;

use crate::overview::Rect;

/// The panel that is the keyboard when the posture does not say.
pub const DEFAULT_KEYS: &str = "DSI-2";

/// duo-posed's name for Microsoft's laptop posture ("compose": one half
/// flat on the table, the other standing, landscape).
pub const LAPTOP_POSTURE: &str = "compose";

/// The layer-shell namespace of the shell's labels on the keyboard panel
/// (the only surface drawn there).
pub const LABELS_NAMESPACE: &str = "duo-laptop-keys";

/// How long the exit key is held to end laptop mode (ms).
pub const EXIT_HOLD_MS: u32 = 600;

/// The exit affordance's width on the input deck's toolbar (the strip's
/// right end). V3 keeps it as a small close affordance, not a wide button.
pub const EXIT_STRIP_W: f64 = 34.0;
/// A profile pill's width.
pub const PROFILE_STRIP_W: f64 = 74.0;
/// The reset-modifiers pill's width.
pub const RESET_STRIP_W: f64 = 90.0;
/// The keyboard-layout pill's width when several layouts are configured.
pub const STRIP_LEFT_W: f64 = 54.0;
/// The WowType language pill's width.
pub const IME_STRIP_W: f64 = 132.0;
/// Between the strip's controls.
pub const STRIP_CONTROL_GAP: f64 = 6.0;
/// The hardware chin's height in the full keyboard (the V3.1 contract).
pub const CHIN_H: f64 = 68.0;
/// The compact deck's left mouse-button flank.
pub const CLICKS_W: f64 = 64.0;
/// The compact deck's right microphone flank.
pub const MIC_W: f64 = 74.0;

/// The keyboard panel's input deck (OpenDuo1's two profiles).
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Deck {
    /// The whole panel is the keyboard: no touchpad, the keys grow into
    /// its room; a candidate/accessory strip is kept at the top.
    #[default]
    Full,
    /// The compact keyboard over the touchpad (the original deck).
    Touchpad,
}

impl Deck {
    /// As the config and the event stream say it.
    pub fn name(&self) -> &'static str {
        match self {
            Deck::Full => "full",
            Deck::Touchpad => "touchpad",
        }
    }

    /// From the config's or `set_laptop`'s word.
    pub fn parse(word: &str) -> Option<Deck> {
        match word {
            "full" => Some(Deck::Full),
            "touchpad" => Some(Deck::Touchpad),
            _ => None,
        }
    }
}

/// The deck the keyboard panel presents. A hardware pointer never hides or
/// reshapes it: the V3.1 contract allows only a physical keyboard to take
/// the deck away. A mouse may be used alongside the virtual touchpad and
/// its dedicated buttons; the preference is the presentation.
pub fn effective_deck(pref: Deck, _ext_pointer: bool) -> Deck {
    pref
}

/// Whether a kind of physical device is plugged (keyboards and pointers
/// counted apart, [`crate::devicereg`]). Never the seat's aggregated
/// capabilities: a virtual keyboard is not a plugged keyboard.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Availability {
    /// At least one trusted device of the kind is there.
    Present,
    /// None is there.
    Absent,
    /// The inventory could not be read completely or a device could not be
    /// classified: never silently treated as absent.
    Unknown,
}

/// The user's choice of laptop mode's screen layout (`laptop_layout`).
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LayoutPref {
    /// Follow the physical keyboard: one plugged, both panels are desktops.
    #[default]
    Auto,
    /// Both panels are desktop outputs whether a keyboard is plugged or
    /// not (the way out when detection cannot tell: `Availability::Unknown`).
    DualDisplay,
    /// The keyboard panel is the input deck whatever is plugged.
    InputDeck,
}

impl LayoutPref {
    /// As the config and the event stream say it.
    pub fn name(&self) -> &'static str {
        match self {
            LayoutPref::Auto => "auto",
            LayoutPref::DualDisplay => "dual_display",
            LayoutPref::InputDeck => "input_deck",
        }
    }

    /// From the config's or `set_laptop`'s word.
    pub fn parse(word: &str) -> Option<LayoutPref> {
        match word {
            "auto" => Some(LayoutPref::Auto),
            "dual_display" | "dual" => Some(LayoutPref::DualDisplay),
            "input_deck" | "deck" => Some(LayoutPref::InputDeck),
            _ => None,
        }
    }
}

/// How the two panels are used after the rules resolve (the effective
/// panel role map).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EffectiveLayout {
    /// Not laptop mode: the panels are the phone's.
    Mobile,
    /// The desk panel and the input deck.
    VirtualInput,
    /// Two desktop outputs: the desk panel and a normal workspace.
    DualDisplay,
}

impl EffectiveLayout {
    /// As the event stream says it.
    pub fn name(&self) -> &'static str {
        match self {
            EffectiveLayout::Mobile => "mobile",
            EffectiveLayout::VirtualInput => "virtual_input",
            EffectiveLayout::DualDisplay => "dual_display",
        }
    }
}

/// The effective layout: laptop mode off is always `Mobile` (a keyboard
/// never turns the phone into a laptop); on, the preference wins over the
/// device rules, and `Auto` shows the deck unless a keyboard one can type
/// on is plugged (`Unknown` fails open: the user keeps a way to type).
pub fn resolve_layout(laptop_on: bool, pref: LayoutPref, keyboard: Availability) -> EffectiveLayout {
    if !laptop_on {
        return EffectiveLayout::Mobile;
    }
    match pref {
        LayoutPref::DualDisplay => EffectiveLayout::DualDisplay,
        LayoutPref::InputDeck => EffectiveLayout::VirtualInput,
        LayoutPref::Auto => match keyboard {
            Availability::Present => EffectiveLayout::DualDisplay,
            Availability::Absent | Availability::Unknown => EffectiveLayout::VirtualInput,
        },
    }
}

/// Whether the keyboard panel is the input deck (not a workspace): the
/// complement of the old `deck_suspended` flag.
pub fn deck_present(layout: EffectiveLayout) -> bool {
    layout == EffectiveLayout::VirtualInput
}

/// Whether the deck's virtual touchpad is on the panel: the input deck
/// is there and the `touchpad` preference asks for it. A hardware pointer
/// never takes it away (V3.1); it may be used beside it.
pub fn virtual_touchpad(layout: EffectiveLayout, pref: Deck, pointer: Availability) -> bool {
    deck_present(layout) && effective_deck(pref, pointer == Availability::Present) == Deck::Touchpad
}

/// How an on-screen keyboard may present on the panels.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OskPresentation {
    /// No on-screen keyboard.
    Hidden,
    /// The input deck is the keyboard; a system OSK would be a second
    /// one, so it is suppressed entirely.
    InputDeck,
    /// A layer surface over the focused output: the mobile auto rules,
    /// or a manual summon in dual display.
    Overlay,
}

/// The on-screen keyboard's presentation: never an `InputDeck` away from
/// the deck layout — in `DualDisplay` a keyboard one can type on auto-hides
/// it, but a manual summon (the bar's button, the quick menu's tile, the
/// client's own unfold) still gets the focused-output overlay, and with no
/// physical keyboard a focused text field summons it too, so a forced dual
/// display keeps a way to type. `wanted`: a focused, enabled text field
/// asks for it (the mobile auto rule); `manual`: the user asked for it.
/// In `Mobile` the platform's own rules apply unchanged (`wanted` covers
/// the keyboard-connected fold: the client folds on the device-state bit).
pub fn osk_presentation(
    layout: EffectiveLayout,
    keyboard: Availability,
    wanted: bool,
    manual: bool,
) -> OskPresentation {
    match layout {
        EffectiveLayout::VirtualInput => OskPresentation::InputDeck,
        EffectiveLayout::Mobile => {
            if wanted || manual {
                OskPresentation::Overlay
            } else {
                OskPresentation::Hidden
            }
        }
        EffectiveLayout::DualDisplay => {
            if manual || (keyboard != Availability::Present && wanted) {
                OskPresentation::Overlay
            } else {
                OskPresentation::Hidden
            }
        }
    }
}

/// The two panels' resolved roles (the effective panel role map), by
/// output name. Mobile: both are the phone's panels (`None`s: there is no
/// primary/secondary split there).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct PanelRoles {
    /// The desk panel (`PrimaryDesktop`): floating windows, the taskbar.
    pub primary: Option<String>,
    /// The second desktop output (`SecondaryDesktop`): a normal
    /// workspace, in `DualDisplay` only.
    pub secondary: Option<String>,
    /// The input-deck panel, in `VirtualInput` only.
    pub input_deck: Option<String>,
}

/// The panels' roles for a resolved layout (`desk`/`keys` from
/// [`panels`]: the keyboard panel is the lower one in the laptop posture).
pub fn panel_roles(laptop_on: bool, layout: EffectiveLayout, desk: &str, keys: &str) -> PanelRoles {
    if !laptop_on || layout == EffectiveLayout::Mobile {
        return PanelRoles { primary: None, secondary: None, input_deck: None };
    }
    PanelRoles {
        primary: Some(desk.to_owned()),
        secondary: (layout == EffectiveLayout::DualDisplay).then(|| keys.to_owned()),
        input_deck: (layout == EffectiveLayout::VirtualInput).then(|| keys.to_owned()),
    }
}

/// A panel-role transition's revision bookkeeping. A layout change is one
/// logical revision across both panels; their vblanks are independent and
/// no cross-CRTC atomic commit is assumed, so the revision counts as
/// *presented* only once every panel that was lit at the transition has
/// flipped a frame of the new scene (a dark panel does not hold it back —
/// it presents the new scene when it wakes). Until then consumers see the
/// applied `current` and the older `presented` apart, and stale revisions
/// never publish: a newer transition replaces the marks.
#[derive(Debug, Default)]
pub struct Revision {
    /// The revision in force (transitions bump it from 1).
    pub current: u64,
    /// The last revision every lit panel presented (`0`: none yet).
    pub presented: u64,
    /// The panels to wait for: `frames_presented` per output name at the
    /// transition — a mark is satisfied when the count passes it or the
    /// panel goes dark.
    pub marks: HashMap<String, u64>,
}

impl Revision {
    /// A role change was applied to the state: the marks drop, the
    /// revision bumps.
    pub fn transition(&mut self) {
        self.current += 1;
        self.marks.clear();
    }

    /// A lit panel at the transition must show a newer frame before the
    /// revision is presented (`count`: its `frames_presented` now).
    pub fn mark(&mut self, output: &str, count: u64) {
        self.marks.insert(output.to_owned(), count);
    }

    /// `satisfied` says a mark is met (the panel presented a newer frame
    /// or went dark). When no mark is left, `presented` catches up with
    /// `current` and the return tells the caller to publish it.
    pub fn check(&mut self, satisfied: impl Fn(&str, u64) -> bool) -> bool {
        if self.presented == self.current {
            return false;
        }
        if !self.marks.iter().all(|(name, mark)| satisfied(name, *mark)) {
            return false;
        }
        self.marks.clear();
        self.presented = self.current;
        true
    }
}

/// What duo-wc.conf says about laptop mode.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    /// `laptop_auto`: the laptop posture turns it on by itself.
    pub auto: bool,
    /// `laptop_keys`: the keyboard panel when the posture does not say.
    pub keys: String,
    /// `laptop_deck`: the input deck (`full` or `touchpad`).
    pub deck: Deck,
    /// `laptop_layout`: the screen layout (auto, dual display or input
    /// deck), over the device rules.
    pub layout: LayoutPref,
}

impl Default for Config {
    fn default() -> Self {
        Config {
            auto: false,
            keys: DEFAULT_KEYS.to_owned(),
            deck: Deck::default(),
            layout: LayoutPref::default(),
        }
    }
}

impl Config {
    /// The config keys this takes.
    pub const KEYS: &'static [&'static str] = &["laptop_auto", "laptop_keys", "laptop_deck", "laptop_layout"];

    /// One `key = value` line.
    pub fn set(&mut self, key: &str, value: &str) -> Result<(), String> {
        match key {
            "laptop_auto" => {
                self.auto = match value {
                    "on" => true,
                    "off" => false,
                    _ => return Err(format!("laptop_auto is on or off, not {value}")),
                };
            }
            "laptop_keys" => {
                if !is_panel_name(value) {
                    return Err(format!("laptop_keys is DSI-1 or DSI-2, not {value}"));
                }
                self.keys = value.to_owned();
            }
            "laptop_deck" => {
                self.deck = Deck::parse(value)
                    .ok_or_else(|| format!("laptop_deck is full or touchpad, not {value}"))?;
            }
            "laptop_layout" => {
                self.layout = LayoutPref::parse(value).ok_or_else(|| {
                    format!("laptop_layout is auto, dual_display or input_deck, not {value}")
                })?;
            }
            other => return Err(format!("unknown key {other}")),
        }
        Ok(())
    }
}

impl Config {
    /// The settings as changed live (Duo Settings through `set_laptop`),
    /// over the config file's: duo-wc keeps them in its state file
    /// (`$XDG_STATE_HOME/duo-wc/laptop`, `auto on|off` and `keys DSI-N`,
    /// one per line), so an older duo-wc never meets a key it does not
    /// know in duo-wc.conf. Lines it does not understand are skipped.
    pub fn with_state(mut self, text: &str) -> Self {
        for line in text.lines() {
            let mut words = line.split_whitespace();
            match (words.next(), words.next()) {
                (Some("auto"), Some("on")) => self.auto = true,
                (Some("auto"), Some("off")) => self.auto = false,
                (Some("keys"), Some(panel)) if is_panel_name(panel) => self.keys = panel.to_owned(),
                (Some("deck"), Some(word)) => {
                    if let Some(deck) = Deck::parse(word) {
                        self.deck = deck;
                    }
                }
                (Some("layout"), Some(word)) => {
                    if let Some(layout) = LayoutPref::parse(word) {
                        self.layout = layout;
                    }
                }
                _ => {}
            }
        }
        self
    }

    /// The state file's text for these settings.
    pub fn state_text(&self) -> String {
        format!(
            "auto {}\nkeys {}\ndeck {}\nlayout {}\n",
            if self.auto { "on" } else { "off" },
            self.keys,
            self.deck.name(),
            self.layout.name()
        )
    }
}

/// DSI-1 or DSI-2.
pub fn is_panel_name(name: &str) -> bool {
    name == "DSI-1" || name == "DSI-2"
}

/// The other panel.
pub fn other_panel(name: &str) -> &'static str {
    if name == "DSI-1" {
        "DSI-2"
    } else {
        "DSI-1"
    }
}

/// The lower panel, from the panels' rotations (DSI-1's, DSI-2's), when
/// both are turned alike to landscape: 90 lays DSI-1 out on top of DSI-2
/// (the device turned clockwise), 270 DSI-2 on top. None otherwise.
pub fn lower_panel(rotations: (u32, u32)) -> Option<&'static str> {
    match rotations {
        (90, 90) => Some("DSI-2"),
        (270, 270) => Some("DSI-1"),
        _ => None,
    }
}

/// The desk and the keyboard panel: the keyboard is the lower panel when
/// the rotations say which, else `preferred`.
pub fn panels(preferred: &str, rotations: (u32, u32)) -> (String, String) {
    let keys =
        lower_panel(rotations).unwrap_or(if is_panel_name(preferred) { preferred } else { DEFAULT_KEYS });
    (other_panel(keys).to_owned(), keys.to_owned())
}

/// Who turned laptop mode on.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Origin {
    /// The user (Duo Settings, the quick menu, `duoctl set_laptop on`).
    Manual,
    /// The laptop posture (`laptop_auto`).
    Auto,
}

/// What the posture rule asks for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AutoStep {
    /// Turn laptop mode on (by the posture).
    TurnOn,
    /// Turn it off (the posture had turned it on and is left).
    TurnOff,
    /// Leave it as it is.
    Nothing,
}

/// The posture rule's memory: whether the user turned laptop mode off
/// while in the laptop posture (it then stays off until the posture is
/// left).
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Auto {
    /// Turned off by hand in the posture.
    pub suppressed: bool,
}

impl Auto {
    /// The posture is now `laptop_posture` (in it or not); `enabled` is
    /// `laptop_auto`, `on` who turned laptop mode on, if it is on.
    pub fn step(&mut self, enabled: bool, laptop_posture: bool, on: Option<Origin>) -> AutoStep {
        if !laptop_posture {
            self.suppressed = false;
            return if on == Some(Origin::Auto) { AutoStep::TurnOff } else { AutoStep::Nothing };
        }
        if enabled && on.is_none() && !self.suppressed {
            AutoStep::TurnOn
        } else {
            AutoStep::Nothing
        }
    }

    /// The user turned laptop mode off; in the posture it stays off.
    pub fn user_off(&mut self, laptop_posture: bool) {
        if laptop_posture {
            self.suppressed = true;
        }
    }
}

/// evdev key codes (linux/input-event-codes.h).
#[allow(missing_docs)]
pub mod code {
    pub const ESC: u32 = 1;
    pub const N1: u32 = 2;
    pub const N2: u32 = 3;
    pub const N3: u32 = 4;
    pub const N4: u32 = 5;
    pub const N5: u32 = 6;
    pub const N6: u32 = 7;
    pub const N7: u32 = 8;
    pub const N8: u32 = 9;
    pub const N9: u32 = 10;
    pub const N0: u32 = 11;
    pub const MINUS: u32 = 12;
    pub const EQUAL: u32 = 13;
    pub const BACKSPACE: u32 = 14;
    pub const TAB: u32 = 15;
    pub const Q: u32 = 16;
    pub const W: u32 = 17;
    pub const E: u32 = 18;
    pub const R: u32 = 19;
    pub const T: u32 = 20;
    pub const Y: u32 = 21;
    pub const U: u32 = 22;
    pub const I: u32 = 23;
    pub const O: u32 = 24;
    pub const P: u32 = 25;
    pub const LEFTBRACE: u32 = 26;
    pub const RIGHTBRACE: u32 = 27;
    pub const ENTER: u32 = 28;
    pub const LEFTCTRL: u32 = 29;
    pub const A: u32 = 30;
    pub const S: u32 = 31;
    pub const D: u32 = 32;
    pub const F: u32 = 33;
    pub const G: u32 = 34;
    pub const H: u32 = 35;
    pub const J: u32 = 36;
    pub const K: u32 = 37;
    pub const L: u32 = 38;
    pub const SEMICOLON: u32 = 39;
    pub const APOSTROPHE: u32 = 40;
    pub const GRAVE: u32 = 41;
    pub const LEFTSHIFT: u32 = 42;
    pub const BACKSLASH: u32 = 43;
    pub const Z: u32 = 44;
    pub const X: u32 = 45;
    pub const C: u32 = 46;
    pub const V: u32 = 47;
    pub const B: u32 = 48;
    pub const N: u32 = 49;
    pub const M: u32 = 50;
    pub const COMMA: u32 = 51;
    pub const DOT: u32 = 52;
    pub const SLASH: u32 = 53;
    pub const RIGHTSHIFT: u32 = 54;
    pub const LEFTALT: u32 = 56;
    pub const SPACE: u32 = 57;
    pub const CAPSLOCK: u32 = 58;
    pub const F1: u32 = 59;
    pub const F2: u32 = 60;
    pub const F3: u32 = 61;
    pub const F4: u32 = 62;
    pub const F5: u32 = 63;
    pub const F6: u32 = 64;
    pub const F7: u32 = 65;
    pub const F8: u32 = 66;
    pub const F9: u32 = 67;
    pub const F10: u32 = 68;
    /// The ISO key left of Z (xkb's `<LSGT>`).
    pub const KEY_102ND: u32 = 86;
    pub const F11: u32 = 87;
    pub const F12: u32 = 88;
    pub const RIGHTCTRL: u32 = 97;
    pub const RIGHTALT: u32 = 100;
    pub const HOME: u32 = 102;
    pub const UP: u32 = 103;
    pub const PAGEUP: u32 = 104;
    pub const LEFT: u32 = 105;
    pub const RIGHT: u32 = 106;
    pub const END: u32 = 107;
    pub const DOWN: u32 = 108;
    pub const PAGEDOWN: u32 = 109;
    pub const INSERT: u32 = 110;
    pub const DELETE: u32 = 111;
    pub const LEFTMETA: u32 = 125;
    pub const VOLUMEDOWN: u32 = 114;
    pub const VOLUMEUP: u32 = 115;
}

/// A modifier key's kind.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ModKind {
    /// Shift.
    Shift,
    /// Control.
    Ctrl,
    /// Alt.
    Alt,
    /// Super (the logo key).
    Super,
    /// The right Alt key: AltGr where the layout has a third level (it
    /// types the symbols drawn small at a cap's bottom right), else Alt.
    #[serde(rename = "altgr")]
    AltGr,
}

/// What a key does.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// A character key: what it shows comes from the keymap ([`Cap`]).
    Char,
    /// Types, with a label of its own (Esc, Enter, an arrow ...).
    Key,
    /// A modifier: held, or latched by a tap ([`Mods`]).
    Mod(ModKind),
    /// Ends laptop mode when held [`EXIT_HOLD_MS`].
    Exit,
    /// The strip's layout cell at the left, only with more than one layout
    /// configured: it shows the layout in force and, tapped, opens the
    /// list of layouts ([`menu`]).
    Menu,
    /// The Fn layer key: held, the keys in [`fn_map`] type their alternate
    /// (Insert, Page Up, Page Down); not a seat key itself.
    Fn,
    /// The dedicated microphone key: a tap toggles WowType's capture in the
    /// shell (never a seat key and never a timer-driven state in duo-wc).
    Voice,
    /// The compact deck's dedicated left mouse button (held while another
    /// finger moves on the touchpad).
    MouseLeft,
    /// The compact deck's dedicated right mouse button (a click).
    MouseRight,
    /// One of the strip's two input-deck profile pills (`deck_touch` /
    /// `deck_full`; older summaries call the kind just `deck`).
    Deck,
    /// Clear every latched or held virtual modifier.
    ResetMods,
    /// The strip's input-method switch (the shell talks to Fcitx5).
    Ime,
}

/// Which part of its cell a key takes (the up and down arrows share one;
/// an ISO board's Enter is two rows tall).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Part {
    /// All of it.
    Whole,
    /// The upper half.
    Top,
    /// The lower half.
    Bottom,
    /// Its row and the one below (the row below leaves its room free).
    Tall,
}

/// One key of the keyboard panel, by its place.
#[derive(Debug, Clone, PartialEq)]
pub struct KeyDef {
    /// A stable name (xkb's key name for a character key: `ad01`; the
    /// shell's, the log's).
    pub id: &'static str,
    /// Its evdev code (0: the exit key and the strip's cells, not keys of
    /// the seat).
    pub code: u32,
    /// What it shows (a character key's comes from the keymap).
    pub label: &'static str,
    /// How wide, in key units (a row is [`ROW_UNITS`]).
    pub units: f64,
    /// What it does.
    pub kind: Kind,
    /// Which part of its cell.
    pub part: Part,
}

/// A row's width in key units.
pub const ROW_UNITS: f64 = 30.0;

fn ch(id: &'static str, code: u32) -> KeyDef {
    KeyDef { id, code, label: "", units: 1.0, kind: Kind::Char, part: Part::Whole }
}

fn key(id: &'static str, code: u32, label: &'static str, units: f64) -> KeyDef {
    KeyDef { id, code, label, units, kind: Kind::Key, part: Part::Whole }
}

fn modkey(id: &'static str, code: u32, label: &'static str, units: f64, kind: ModKind) -> KeyDef {
    KeyDef { id, code, label, units, kind: Kind::Mod(kind), part: Part::Whole }
}

use code::*;

/// The digit row's character keys (xkb `<TLDE>`, `<AE01>` ... `<AE12>`).
const DIGIT_KEYS: [(&str, u32); 13] = [
    ("tlde", GRAVE),
    ("ae01", N1),
    ("ae02", N2),
    ("ae03", N3),
    ("ae04", N4),
    ("ae05", N5),
    ("ae06", N6),
    ("ae07", N7),
    ("ae08", N8),
    ("ae09", N9),
    ("ae10", N0),
    ("ae11", MINUS),
    ("ae12", EQUAL),
];

/// The top letter row's (`<AD01>` ... `<AD12>`).
const Q_KEYS: [(&str, u32); 12] = [
    ("ad01", Q),
    ("ad02", W),
    ("ad03", E),
    ("ad04", R),
    ("ad05", T),
    ("ad06", Y),
    ("ad07", U),
    ("ad08", I),
    ("ad09", O),
    ("ad10", P),
    ("ad11", LEFTBRACE),
    ("ad12", RIGHTBRACE),
];

/// The home row's (`<AC01>` ... `<AC11>`).
const A_KEYS: [(&str, u32); 11] = [
    ("ac01", A),
    ("ac02", S),
    ("ac03", D),
    ("ac04", F),
    ("ac05", G),
    ("ac06", H),
    ("ac07", J),
    ("ac08", K),
    ("ac09", L),
    ("ac10", SEMICOLON),
    ("ac11", APOSTROPHE),
];

/// The bottom letter row's (`<AB01>` ... `<AB10>`).
const Z_KEYS: [(&str, u32); 10] = [
    ("ab01", Z),
    ("ab02", X),
    ("ab03", C),
    ("ab04", V),
    ("ab05", B),
    ("ab06", N),
    ("ab07", M),
    ("ab08", COMMA),
    ("ab09", DOT),
    ("ab10", SLASH),
];

/// Every character key's evdev code (both boards').
pub fn char_codes() -> impl Iterator<Item = u32> {
    DIGIT_KEYS
        .iter()
        .chain(Q_KEYS.iter())
        .chain(A_KEYS.iter())
        .chain(Z_KEYS.iter())
        .map(|(_, c)| *c)
        .chain([BACKSLASH, KEY_102ND])
}

/// Which board: ISO (102 keys: the key left of Z, a tall Enter, the key
/// left of it on the home row) or ANSI (101: a long left Shift, the
/// backslash key above Enter).
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Form {
    /// ISO.
    pub iso: bool,
}

/// The evdev code a key emits while the Fn layer is held, else itself.
/// The layer is for the keys no cap of their own would fit: Insert, Page
/// Up and Page Down (Fn+Delete, Fn+Up, Fn+Down) and Home/End on the arrows,
/// as on a small laptop.
pub fn fn_map(code: u32) -> u32 {
    match code {
        DELETE => INSERT,
        UP => PAGEUP,
        DOWN => PAGEDOWN,
        LEFT => HOME,
        RIGHT => END,
        other => other,
    }
}

/// The label of a key's Fn-layer alternate (its cap's corner).
pub fn fn_label(code: u32) -> &'static str {
    match code {
        DELETE => "Ins",
        UP => "Pg↑",
        DOWN => "Pg↓",
        LEFT => "Home",
        RIGHT => "End",
        _ => "",
    }
}

/// The keyboard's rows for a board and a deck, top (the hinge side in
/// landscape) first: V3.1's Linux six-row board on an exact 30-column grid.
/// ANSI is the prototype's grid directly. ISO keeps its tall Enter and the
/// key left of Z within the same columns; the home row's last three columns
/// are the tall Enter reaching down from the row above.
pub fn rows(form: Form, deck: Deck) -> Vec<Vec<KeyDef>> {
    let chu = |(id, code): (&'static str, u32), units: f64| KeyDef { units, ..ch(id, code) };

    // Row 1: Esc(3) + F1..F12(12 * 2) + Del(3) = 30. Home/End live in
    // the full deck's hardware chin, not in this row.
    let mut top = vec![key("esc", ESC, "Esc", 3.0)];
    let fkeys = [
        ("f1", F1, "F1"),
        ("f2", F2, "F2"),
        ("f3", F3, "F3"),
        ("f4", F4, "F4"),
        ("f5", F5, "F5"),
        ("f6", F6, "F6"),
        ("f7", F7, "F7"),
        ("f8", F8, "F8"),
        ("f9", F9, "F9"),
        ("f10", F10, "F10"),
        ("f11", F11, "F11"),
        ("f12", F12, "F12"),
    ];
    top.extend(fkeys.iter().map(|&(id, code, label)| key(id, code, label, 2.0)));
    top.push(key("delete", DELETE, "Del", 3.0));

    // Row 2: thirteen character keys(13 * 2) + Backspace(4) = 30.
    let mut digits: Vec<KeyDef> = DIGIT_KEYS.iter().map(|&k| chu(k, 2.0)).collect();
    digits.push(key("backspace", BACKSPACE, "⌫", 4.0));

    let mut q = vec![key("tab", TAB, "Tab", 3.0)];
    q.extend(Q_KEYS.iter().map(|&k| chu(k, 2.0)));
    let mut a = Vec::new();
    let mut z = Vec::new();
    if form.iso {
        // Row 3 ISO: Tab3 + ad01..ad12(24) + tall Enter3 = 30.
        q.push(KeyDef {
            id: "enter",
            code: ENTER,
            label: "Enter",
            units: 3.0,
            kind: Kind::Key,
            part: Part::Tall,
        });
        // Row 4 ISO: Caps3 + ac01..ac11(22) + backslash2, with Enter's
        // three columns reaching down at the right = 30 geometrically.
        a.push(key("capslock", CAPSLOCK, "Caps", 3.0));
        a.extend(A_KEYS.iter().map(|&k| chu(k, 2.0)));
        a.push(chu(("bksl", BACKSLASH), 2.0));
        // Row 5 ISO: Shift4 + lsgt2 + ab01..ab10(20) + Shift4 = 30.
        z.push(modkey("shift_l", LEFTSHIFT, "Shift", 4.0, ModKind::Shift));
        z.push(chu(("lsgt", KEY_102ND), 2.0));
        z.extend(Z_KEYS.iter().map(|&k| chu(k, 2.0)));
        z.push(modkey("shift_r", RIGHTSHIFT, "Shift", 4.0, ModKind::Shift));
    } else {
        // Row 3 ANSI: Tab3 + ad01..ad12(24) + backslash3 = 30.
        q.push(chu(("bksl", BACKSLASH), 3.0));
        // Row 4 ANSI: Caps4 + ac01..ac11(22) + Enter4 = 30.
        a.push(key("capslock", CAPSLOCK, "Caps", 4.0));
        a.extend(A_KEYS.iter().map(|&k| chu(k, 2.0)));
        a.push(key("enter", ENTER, "Enter", 4.0));
        // Row 5 ANSI: Shift5 + ab01..ab10(20) + Shift5 = 30.
        z.push(modkey("shift_l", LEFTSHIFT, "Shift", 5.0, ModKind::Shift));
        z.extend(Z_KEYS.iter().map(|&k| chu(k, 2.0)));
        z.push(modkey("shift_r", RIGHTSHIFT, "Shift", 5.0, ModKind::Shift));
    }

    // Row 6: Ctrl3 + Super3 + Alt3 + Space12 + right Alt3 + arrows6 = 30.
    // The arrow cluster is Left2 + Up2/Down2 + Right2; the down arrow
    // shares the up arrow's cell vertically. Right Alt is a normal Linux
    // Alt/AltGr key, never the voice trigger.
    let space = vec![
        modkey("ctrl_l", LEFTCTRL, "Ctrl", 3.0, ModKind::Ctrl),
        modkey("super", LEFTMETA, "Super", 3.0, ModKind::Super),
        modkey("alt_l", LEFTALT, "Alt", 3.0, ModKind::Alt),
        key("space", SPACE, "", 12.0),
        modkey("alt_r", RIGHTALT, "Alt", 3.0, ModKind::AltGr),
        key("left", LEFT, "←", 2.0),
        KeyDef { id: "up", code: UP, label: "↑", units: 2.0, kind: Kind::Key, part: Part::Top },
        KeyDef { id: "down", code: DOWN, label: "↓", units: 0.0, kind: Kind::Key, part: Part::Bottom },
        key("right", RIGHT, "→", 2.0),
    ];
    let _ = deck; // Both profiles use the same V3.1 six-row board.
    vec![top, digits, q, a, z, space]
}

/// How many rows the keyboard has.
pub const ROW_COUNT: usize = 6;

/// What a character key shows in one layout: its symbol plain, with Shift,
/// with AltGr (empty: none, or the same as plain / shifted).
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Cap {
    /// Plain.
    pub base: String,
    /// With Shift.
    pub shift: String,
    /// With AltGr (the third level).
    pub altgr: String,
}

/// One layout (one group of the seat's keymap) as the keyboard panel
/// shows it.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct GroupKeys {
    /// The layout (`de`) and its variant.
    pub entry: crate::kbdlayout::Entry,
    /// Its board.
    pub form: Form,
    /// The right Alt key is AltGr (ISO_Level3_Shift) in this layout.
    pub altgr: bool,
    /// Each character key's cap, by evdev code.
    pub caps: HashMap<u32, Cap>,
}

use smithay::input::keyboard::xkb;

/// What a symbol looks like on a cap: its character; a dead key's accent
/// (`dead_acute`: ´); nothing for a symbol that is no character.
pub fn glyph(sym: xkb::Keysym) -> String {
    if sym == xkb::Keysym::NoSymbol {
        return String::new();
    }
    let name = xkb::keysym_get_name(sym);
    if let Some(dead) = name.strip_prefix("dead_") {
        return dead_glyph(dead).to_owned();
    }
    let text = xkb::keysym_to_utf8(sym);
    if text.is_empty() || text.chars().any(char::is_control) {
        String::new()
    } else {
        text
    }
}

fn dead_glyph(name: &str) -> &'static str {
    match name {
        "grave" => "`",
        "acute" => "´",
        "circumflex" => "^",
        "tilde" | "perispomeni" => "~",
        "macron" => "¯",
        "breve" => "˘",
        "abovedot" => "˙",
        "diaeresis" => "¨",
        "abovering" => "˚",
        "doubleacute" => "˝",
        "caron" => "ˇ",
        "cedilla" => "¸",
        "ogonek" => "˛",
        "iota" => "ͺ",
        "belowdot" => ".",
        "stroke" => "/",
        "currency" => "¤",
        "greek" => "α",
        _ => "◌",
    }
}

/// The xkb key code of an evdev code.
fn kc(code: u32) -> xkb::Keycode {
    xkb::Keycode::new(code + 8)
}

/// One layout of a keymap (group `group`) as the keyboard panel shows it:
/// each character key's symbols plain, with Shift (the left Shift key
/// pressed) and with AltGr (the right Alt key pressed, where it is
/// ISO_Level3_Shift in this layout), read from xkb's own state; the board
/// ISO when this layout has the key left of Z and it types a symbol no other
/// key types plainly or shifted (Hungarian í, German <), else ANSI (US: its
/// < is Shift + comma).
pub fn group_keys(keymap: &xkb::Keymap, group: u32, entry: crate::kbdlayout::Entry) -> GroupKeys {
    let state_with = |pressed: Option<u32>| {
        let mut state = xkb::State::new(keymap);
        state.update_mask(0, 0, 0, 0, 0, group);
        if let Some(code) = pressed {
            state.update_key(kc(code), xkb::KeyDirection::Down);
        }
        state
    };
    let plain = state_with(None);
    let shifted = state_with(Some(LEFTSHIFT));
    let altgr = keymap.key_get_syms_by_level(kc(RIGHTALT), group, 0).contains(&xkb::Keysym::ISO_Level3_Shift);
    let third = altgr.then(|| state_with(Some(RIGHTALT)));
    let mut caps = HashMap::new();
    for code in char_codes() {
        let base = glyph(plain.key_get_one_sym(kc(code)));
        let shift = glyph(shifted.key_get_one_sym(kc(code)));
        let mut alt = third.as_ref().map(|s| glyph(s.key_get_one_sym(kc(code)))).unwrap_or_default();
        if alt == base || alt == shift {
            alt.clear();
        }
        let shift = if shift == base { String::new() } else { shift };
        caps.insert(code, Cap { base, shift, altgr: alt });
    }
    // ISO: this layout has the key left of Z (not borrowed from the first
    // layout, as xkb does for a key a later layout leaves out: `de,us`'s US
    // would type < there) and it types something of its own.
    let lsgt = plain.key_get_one_sym(kc(KEY_102ND));
    let iso = group < keymap.num_layouts_for_key(kc(KEY_102ND))
        && lsgt != xkb::Keysym::NoSymbol
        && !char_codes()
            .filter(|&c| c != KEY_102ND)
            .any(|c| plain.key_get_one_sym(kc(c)) == lsgt || shifted.key_get_one_sym(kc(c)) == lsgt);
    GroupKeys { entry, form: Form { iso }, altgr, caps }
}

/// Every layout of the seat's keymap as the keyboard panel shows it.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Board {
    /// By group.
    pub groups: Vec<GroupKeys>,
}

impl Board {
    /// The board of the keymap these names compile to (the seat's own:
    /// [`crate::keymapsync::seat_xkb_config`]'s names), `entries` naming
    /// its groups. None when it does not compile.
    pub fn compile(names: &crate::config::Xkb, entries: &[crate::kbdlayout::Entry]) -> Option<Board> {
        let context = xkb::Context::new(xkb::CONTEXT_NO_FLAGS);
        let options = (!names.options.is_empty()).then(|| names.options.clone());
        let keymap = xkb::Keymap::new_from_names(
            &context,
            "",
            &names.model,
            &names.layout,
            &names.variant,
            options,
            xkb::KEYMAP_COMPILE_NO_FLAGS,
        )?;
        let groups = (0..keymap.num_layouts())
            .map(|g| group_keys(&keymap, g, entries.get(g as usize).cloned().unwrap_or_default()))
            .collect();
        Some(Board { groups })
    }

    /// Layout `group`'s keys (the first's for a group past the end).
    pub fn group(&self, group: u32) -> Option<&GroupKeys> {
        self.groups.get(group as usize).or_else(|| self.groups.first())
    }
}

/// A key where it is on the panel (panel-local logical px).
#[derive(Debug, Clone, PartialEq)]
pub struct Key {
    /// What it is.
    pub def: KeyDef,
    /// Its cell: where a finger hits it (the gaps belong to the keys).
    pub cell: Rect,
    /// Its cap: what is drawn (the profile's visual gap inside the cell).
    pub cap: Rect,
}

/// The keyboard panel's picture and touch areas.
#[derive(Debug, Clone, PartialEq)]
pub struct Layout {
    /// The panel's size it was made for (logical px, as it reads).
    pub size: (f64, f64),
    /// The board it was made for.
    pub form: Form,
    /// The deck it was made for.
    pub deck: Deck,
    /// The keys, row by row.
    pub keys: Vec<Key>,
    /// The keys' area (their cells' bounds).
    pub board: Rect,
    /// The recessed keywell behind the keys (visual only; hits use `board`).
    pub well: Rect,
    /// A row's height.
    pub row_h: f64,
    /// The touchpad (empty in the full deck: none there).
    pub touchpad: Rect,
    /// The candidate/accessory strip.
    pub strip: Rect,
    /// The hardware chin (empty in the compact deck).
    pub chin: Rect,
    /// How many layouts the seat's list had when this layout was made:
    /// the strip's menu cell exists only above one.
    pub layouts: usize,
}

/// Room around the keys and the touchpad (logical px).
pub const MARGIN: f64 = 6.0;
/// Between two compact-deck key caps.
pub const GAP_COMPACT: f64 = 3.0;
/// Between two full-deck key caps.
pub const GAP_FULL: f64 = 4.5;
/// The compact cap's height/width ratio: low enough to leave the touchpad
/// room, high enough to remain a real finger target.
pub const COMPACT_KEY_ASPECT: f64 = 0.85;
/// The full cap's height/width ratio, inside V3.1's 1.12–1.18 band.
pub const FULL_KEY_ASPECT: f64 = 1.165;
/// The function row's cap height as a fraction of a letter row's cap.
pub const F_ROW_RATIO: f64 = 0.70;
/// The compact landscape keyboard stage as a fraction of panel height.
pub const COMPACT_STAGE_RATIO: f64 = 0.50;
/// Vertical room around the compact board inside its keywell.
pub const WELL_PAD_COMPACT: f64 = 5.5;
/// Vertical room around the full board inside its keywell.
pub const WELL_PAD_FULL: f64 = 7.5;
/// Between the keys and the touchpad.
pub const SPACING: f64 = 14.0;
/// The candidate/accessory strip's visual height.
pub const STRIP_H: f64 = 24.0;
/// Between the strip and the keys.
pub const STRIP_GAP: f64 = 8.0;

/// The keyboard panel laid out for a panel of `w` x `h` logical px as it
/// reads, for the deck `deck` and `layouts` configured keyboard layouts:
/// the compact deck keeps the keys at the top (along the hinge in
/// landscape, at the bottom in portrait) and the touchpad over the rest;
/// the full deck drops the touchpad, anchors the keys to the panel's
/// bottom edge in laptop proportions (a slimmer function row, a gap under
/// it, the spec's letter-row heights) and puts the candidate/accessory
/// strip right above the board — the room left stays above it, the keys
/// are never stretched into tall rectangles. The strip's left cell (the
/// layout list's opener) exists only with `layouts` above one.
pub fn layout(w: f64, h: f64, form: Form, deck: Deck, layouts: usize) -> Layout {
    let landscape = w >= h;
    let unit = (w - 2.0 * MARGIN) / ROW_UNITS;
    let rows_n = ROW_COUNT as f64;
    let full = deck == Deck::Full;
    // The visual gap is part of each key's cell, so cap height is
    // `row_h - gap`. Width and height are coupled by cap aspect, never by
    // stretching the keyboard into whatever vertical room happens to be left.
    let gap = if full { GAP_FULL } else { GAP_COMPACT };
    let aspect = if full { FULL_KEY_ASPECT } else { COMPACT_KEY_ASPECT };
    let row0_for = |rh: f64| (rh - gap).max(1.0) * F_ROW_RATIO + gap;
    let board_h_for = |rh: f64| row0_for(rh) + rh * (rows_n - 1.0);
    let fit_row_h =
        |stage_h: f64, pad: f64| ((stage_h - 2.0 * pad - 0.3 * gap) / (rows_n - 1.0 + F_ROW_RATIO)).max(0.0);
    let desired_row_h = (unit * 2.0 - gap).max(1.0) * aspect + gap;
    let stage_top = MARGIN + STRIP_H + STRIP_GAP;
    let chin = if full { Rect::new(0.0, h - CHIN_H, w, CHIN_H) } else { Rect::new(0.0, 0.0, 0.0, 0.0) };
    let (row_h, board_y, well) = if full {
        // Profile B: a bounded recessed keywell centred between the strip
        // and chin. The well owns the necessary negative space; the caps
        // keep their laptop proportions instead of filling the panel.
        let stage_bottom = chin.y - STRIP_GAP;
        let stage_h = (stage_bottom - stage_top).max(0.0);
        let rh = desired_row_h.min(fit_row_h(stage_h, WELL_PAD_FULL)).clamp(30.0, 74.0);
        let board_h = board_h_for(rh);
        let well_h = (stage_h * 0.80).max(board_h + 2.0 * WELL_PAD_FULL).min(stage_h);
        let well_y = stage_top + (stage_h - well_h).max(0.0) / 2.0;
        let board_y = well_y + (well_h - board_h).max(0.0) / 2.0;
        (rh, board_y, Rect::new(MARGIN, well_y, unit * ROW_UNITS, well_h))
    } else if landscape {
        // Profile A: the keywell keeps a bounded half-height stage even
        // though its caps are compact. Only the space below that stage is
        // touchpad, so the pad grows modestly rather than swallowing the
        // whole lower panel.
        let stage_h = (h * COMPACT_STAGE_RATIO).max(0.0);
        let rh = desired_row_h.min(fit_row_h(stage_h, 0.0)).clamp(30.0, 56.0);
        let board_h = board_h_for(rh);
        let board_y = stage_top + (stage_h - board_h).max(0.0) / 2.0;
        (rh, board_y, Rect::new(MARGIN, stage_top, unit * ROW_UNITS, stage_h))
    } else {
        let rh = ((h * 0.40 - 2.0 * MARGIN) / rows_n).clamp(30.0, 52.0);
        let board_h = board_h_for(rh);
        let board_y = h - MARGIN - board_h;
        let well_y = (board_y - WELL_PAD_COMPACT).max(MARGIN);
        let well_bottom = (board_y + board_h + WELL_PAD_COMPACT).min(h - MARGIN);
        (rh, board_y, Rect::new(MARGIN, well_y, unit * ROW_UNITS, (well_bottom - well_y).max(board_h)))
    };
    let row0_h = row0_for(row_h);
    let row0_gap = 0.0;
    let board_h = board_h_for(row_h);
    let board = Rect::new(MARGIN, board_y, unit * ROW_UNITS, board_h);
    // Both decks' toolbar. Profile B's stays at the top in the same place
    // as Profile A's; the compact deck's board starts directly below it.
    let strip = if full || landscape {
        Rect::new(MARGIN, MARGIN, w - 2.0 * MARGIN, STRIP_H)
    } else {
        Rect::new(MARGIN, (board_y - STRIP_GAP - STRIP_H).max(MARGIN), w - 2.0 * MARGIN, STRIP_H)
    };
    let mut keys = Vec::new();
    let mut y = board_y;
    for (r, row) in rows(form, deck).into_iter().enumerate() {
        let rh = if r == 0 { row0_h } else { row_h };
        let mut x = MARGIN;
        let mut last_w = 0.0;
        for def in row {
            // A key of zero width shares the cell before it (the down arrow
            // under the up arrow).
            let (cx, cw) = if def.units == 0.0 { (x - last_w, last_w) } else { (x, def.units * unit) };
            let cell = match def.part {
                Part::Whole => Rect::new(cx, y, cw, rh),
                Part::Tall => Rect::new(cx, y, cw, 2.0 * rh),
                Part::Top => Rect::new(cx, y, cw, rh / 2.0),
                Part::Bottom => Rect::new(cx, y + rh / 2.0, cw, rh / 2.0),
            };
            let half = gap / 2.0;
            let cap = match def.part {
                Part::Whole | Part::Tall => cell.inset(half),
                Part::Top => Rect::new(cell.x + half, cell.y + half, cell.w - gap, cell.h - half - 1.0),
                Part::Bottom => Rect::new(cell.x + half, cell.y + 1.0, cell.w - gap, cell.h - half - 1.0),
            };
            if def.units > 0.0 {
                x += cw;
                last_w = cw;
            }
            keys.push(Key { def, cell, cap });
        }
        y += rh + if r == 0 { row0_gap } else { 0.0 };
    }
    // V3's borderless utility strip: profile pills and reset at the left,
    // the WowType language pill and a small close affordance at the right.
    // With several keyboard layouts a compact layout pill remains available
    // (the existing layout menu must not regress), but the common one-layout
    // case is exactly the prototype's three-left/one-right arrangement.
    let control_h = strip.h;
    let control_y = strip.y;
    let mut strip_key = |id, label, kind, x, w| {
        // Small controls are what V3 shows; they are not small targets.
        // The hit cell takes the strip's whole height and a little of the
        // gap beside the pill (never overlapping the next control), while
        // the cap and labels keep the prototype's compact geometry.
        let visual = Rect::new(x, control_y, w, control_h);
        let hit_x = (x - 2.0).max(strip.x);
        let hit_right = (x + w + 2.0).min(strip.x + strip.w);
        let hit_bottom = (strip.y + strip.h + STRIP_GAP).min(board_y);
        let cell = Rect::new(hit_x, strip.y, hit_right - hit_x, (hit_bottom - strip.y).max(strip.h));
        keys.push(Key {
            def: KeyDef { id, code: 0, label, units: 0.0, kind, part: Part::Whole },
            cell,
            cap: visual.inset(1.0),
        });
    };
    let mut x = strip.x + 2.0;
    strip_key("deck_touch", "触控板", Kind::Deck, x, PROFILE_STRIP_W);
    x += PROFILE_STRIP_W + STRIP_CONTROL_GAP;
    strip_key("deck_full", "全键盘", Kind::Deck, x, PROFILE_STRIP_W);
    x += PROFILE_STRIP_W + STRIP_CONTROL_GAP;
    strip_key("reset_mods", "重置修饰", Kind::ResetMods, x, RESET_STRIP_W);
    x += RESET_STRIP_W + STRIP_CONTROL_GAP;
    if layouts > 1 {
        strip_key("menu", "", Kind::Menu, x, STRIP_LEFT_W);
    }
    let exit_x = strip.x + strip.w - EXIT_STRIP_W - 2.0;
    let ime_x = (exit_x - STRIP_CONTROL_GAP - IME_STRIP_W).max(x + STRIP_LEFT_W + STRIP_CONTROL_GAP);
    strip_key("ime", "", Kind::Ime, ime_x, IME_STRIP_W);
    strip_key("exit", "", Kind::Exit, exit_x, EXIT_STRIP_W);
    let touchpad = if full {
        Rect::new(0.0, 0.0, 0.0, 0.0)
    } else {
        let zone = if landscape {
            let top = well.y + well.h + SPACING;
            Rect::new(MARGIN, top, w - 2.0 * MARGIN, (h - MARGIN - 4.0 - top).max(0.0))
        } else {
            let bottom = strip.y - SPACING;
            Rect::new(MARGIN + 2.0, MARGIN + 2.0, w - 2.0 * MARGIN - 4.0, (bottom - MARGIN - 2.0).max(0.0))
        };
        // V3.1: the two real mouse buttons live in the left flank and the
        // microphone in the right flank; only the middle is the touchpad.
        let pad = Rect::new(zone.x + CLICKS_W, zone.y, (zone.w - CLICKS_W - MIC_W).max(0.0), zone.h);
        if zone.w >= CLICKS_W + MIC_W + 80.0 && zone.h >= 64.0 {
            // V3: the mouse controls are the 44 px circles; the microphone
            // is a 64 x 54 rounded rectangle, not a keycap or a circle.
            let d = 44.0_f64.min(zone.h * 0.30).max(30.0);
            let mut round_key = |id, label, kind, cx, cy| {
                let cell = Rect::new(cx - d / 2.0, cy - d / 2.0, d, d);
                keys.push(Key {
                    def: KeyDef { id, code: 0, label, units: 0.0, kind, part: Part::Whole },
                    cell,
                    cap: cell.inset(1.0),
                });
            };
            let lx = zone.x + CLICKS_W / 2.0;
            round_key("mouse_left", "左键", Kind::MouseLeft, lx, zone.y + zone.h * 0.32);
            round_key("mouse_right", "右键", Kind::MouseRight, lx, zone.y + zone.h * 0.72);
            let mic_w = 64.0_f64.min(MIC_W - 8.0);
            let mic_h = 54.0_f64.min(zone.h * 0.42);
            let flank_x = zone.x + zone.w - MIC_W;
            let visual =
                Rect::new(flank_x + (MIC_W - mic_w) / 2.0, zone.y + (zone.h - mic_h) / 2.0, mic_w, mic_h);
            // The compact deck's only microphone control is small visually,
            // but the whole reserved right flank is already unavailable to
            // the touchpad: let the hit cell use that flank plus a modest
            // vertical margin instead of making the 64 x 54 picture itself
            // the exact target at the panel edge.
            let hit_y = (visual.y - 8.0).max(zone.y);
            let hit_bottom = (visual.y + visual.h + 8.0).min(zone.y + zone.h);
            let cell = Rect::new(flank_x, hit_y, MIC_W, hit_bottom - hit_y);
            keys.push(Key {
                def: KeyDef {
                    id: "voice",
                    code: 0,
                    label: "🎙",
                    units: 0.0,
                    kind: Kind::Voice,
                    part: Part::Whole,
                },
                cell,
                cap: visual.inset(1.0),
            });
        }
        pad
    };
    if full {
        // The 68 px hardware chin: compact 32 px pills at the left, the
        // tactile 38 px summon pill centred, and a 38 px rounded coral
        // microphone at the right. Home/End and volume are real seat keys;
        // the volume pair follows the same event path as the phone's buttons.
        let mut chin_key = |id, code, label, kind, x, y, w, h| {
            // The chin's controls are compact visually, but they are not
            // small targets: a finger gets the chin's whole height and the
            // small gaps beside the cap. Two logical px each way exactly
            // shares the four-pixel gaps in the left cluster without
            // overlapping the next control.
            let visual = Rect::new(x, y, w, h);
            let hit_x = (x - 2.0).max(chin.x);
            let hit_right = (x + w + 2.0).min(chin.x + chin.w);
            let cell = Rect::new(hit_x, chin.y, hit_right - hit_x, chin.h);
            keys.push(Key {
                def: KeyDef { id, code, label, units: 0.0, kind, part: Part::Whole },
                cell,
                cap: visual.inset(1.0),
            });
        };
        let y32 = chin.y + (chin.h - 32.0) / 2.0;
        chin_key("chin_home", HOME, "Home", Kind::Key, MARGIN + 4.0, y32, 54.0, 32.0);
        chin_key("chin_end", END, "End", Kind::Key, MARGIN + 62.0, y32, 54.0, 32.0);
        chin_key("vol_down", VOLUMEDOWN, "🔉", Kind::Key, MARGIN + 120.0, y32, 38.0, 32.0);
        chin_key("vol_up", VOLUMEUP, "🔊", Kind::Key, MARGIN + 162.0, y32, 38.0, 32.0);
        let y38 = chin.y + (chin.h - 38.0) / 2.0;
        let summon_w = 170.0_f64.min(w * 0.24);
        chin_key("touchpad_call", 0, "唤出触控板", Kind::Deck, (w - summon_w) / 2.0, y38, summon_w, 38.0);
        let mic_w = 86.0_f64.min(w * 0.12);
        chin_key("voice", 0, "🎙", Kind::Voice, w - MARGIN - 8.0 - mic_w, y38, mic_w, 38.0);
    }
    Layout { size: (w, h), form, deck, keys, board, well, row_h, touchpad, strip, chin, layouts }
}

impl Layout {
    /// The key a finger at `(x, y)` (panel-local) is on: the cell it is in.
    /// The toolbar's keys live off the board (the exit affordance on the
    /// strip); inside the board, a finger just past a row's end still
    /// finds the nearest cell.
    pub fn key_at(&self, x: f64, y: f64) -> Option<usize> {
        self.keys.iter().position(|k| k.cell.contains(x, y)).or_else(|| {
            if !self.board.contains(x, y) {
                return None;
            }
            // Rounding at a row's end: the nearest cell.
            self.keys
                .iter()
                .enumerate()
                .min_by(|(_, a), (_, b)| {
                    dist2(a.cell, x, y).partial_cmp(&dist2(b.cell, x, y)).unwrap_or(std::cmp::Ordering::Equal)
                })
                .map(|(i, _)| i)
        })
    }

    /// Whether `(x, y)` is on the touchpad.
    pub fn on_touchpad(&self, x: f64, y: f64) -> bool {
        self.touchpad.contains(x, y)
    }

    /// The key with this id.
    pub fn index_of(&self, id: &str) -> Option<usize> {
        self.keys.iter().position(|k| k.def.id == id)
    }
}

fn dist2(r: Rect, x: f64, y: f64) -> f64 {
    let dx = (r.x - x).max(0.0).max(x - (r.x + r.w));
    let dy = (r.y - y).max(0.0).max(y - (r.y + r.h));
    dx * dx + dy * dy
}

/// The layouts the list offers besides the configured ones, in this
/// order: US English first, then the rest by their names in their own
/// language (Deutsch, English (UK), Español, Français, Italiano, Polski).
pub const COMMON_LAYOUTS: [&str; 7] = ["us", "de", "gb", "es", "fr", "it", "pl"];

/// One entry of the list of layouts.
#[derive(Debug, Clone, PartialEq)]
pub struct MenuItem {
    /// The layout.
    pub entry: crate::kbdlayout::Entry,
    /// In the seat's list already.
    pub configured: bool,
    /// The one in force.
    pub active: bool,
    /// Where a finger picks it.
    pub cell: Rect,
    /// What is drawn.
    pub cap: Rect,
}

/// The list of layouts the strip's menu cell opens: the configured ones
/// (the one in force marked), then [`COMMON_LAYOUTS`] not among them
/// (picked: added to the list) while there is room for one more.
#[derive(Debug, Clone, PartialEq)]
pub struct Menu {
    /// Its panel (over the keys, above the bottom row).
    pub rect: Rect,
    /// The layouts.
    pub items: Vec<MenuItem>,
}

/// Room inside the list's panel around its entries.
const MENU_PAD: f64 = 6.0;

/// The list of layouts over this keyboard.
pub fn menu(layout: &Layout, configured: &[crate::kbdlayout::Entry], active: u32) -> Menu {
    let mut entries: Vec<(crate::kbdlayout::Entry, bool)> =
        configured.iter().map(|e| (e.clone(), true)).collect();
    if configured.len() < crate::kbdlayout::MAX_LAYOUTS {
        for name in COMMON_LAYOUTS {
            if !configured.iter().any(|e| e.layout == name) {
                entries.push((crate::kbdlayout::Entry::new(name, ""), false));
            }
        }
    }
    let cols = entries.len().clamp(1, 4);
    let rows = entries.len().div_ceil(cols).max(1);
    // Whole rows of keys covered (a row half under it would show caps
    // without labels), the entries inside.
    let h = rows as f64 * layout.row_h;
    let item_w = (layout.board.w - 2.0 * MENU_PAD) / 4.0;
    let item_h = (h - 2.0 * MENU_PAD) / rows as f64;
    let w = cols as f64 * item_w + 2.0 * MENU_PAD;
    // Above the bottom row, centred on the keys.
    let bottom = layout.board.y + layout.board.h - layout.row_h;
    let rect = Rect::new(layout.board.x + (layout.board.w - w) / 2.0, (bottom - h).max(layout.board.y), w, h);
    let items = entries
        .into_iter()
        .enumerate()
        .map(|(i, (entry, configured))| {
            let cell = Rect::new(
                rect.x + MENU_PAD + (i % cols) as f64 * item_w,
                rect.y + MENU_PAD + (i / cols) as f64 * item_h,
                item_w,
                item_h,
            );
            MenuItem {
                entry,
                configured,
                active: configured && i as u32 == active,
                cell,
                cap: cell.inset(GAP_COMPACT / 2.0),
            }
        })
        .collect();
    Menu { rect, items }
}

impl Menu {
    /// The entry a finger at `(x, y)` is on.
    pub fn item_at(&self, x: f64, y: f64) -> Option<usize> {
        self.items.iter().position(|i| i.cell.contains(x, y))
    }
}

/// A key event to send to the seat (evdev code).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Ev {
    /// Pressed.
    Press(u32),
    /// Released.
    Release(u32),
}

/// One modifier kind's state on the touch keyboard.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct ModState {
    /// The key pressed in the seat for it (the first of its keys touched).
    seat_code: u32,
    /// Fingers on its keys now.
    fingers: usize,
    /// Another key was pressed while a finger held it.
    used: bool,
    /// It was latched when a finger came down on it: that tap lets it go.
    unlatch: bool,
    /// Latched: down in the seat with no finger on it, for the next key.
    latched: bool,
}

/// The modifier keys of a touch keyboard.
///
/// A modifier held while another key is pressed works as on a keyboard. A
/// modifier tapped on its own (down and up, nothing else meanwhile) stays
/// down, latched, for the next key: after that key is let go, it is let go
/// too. A latched modifier tapped again is let go. Both keys of a kind
/// (two Shifts) press it once.
#[derive(Debug, Default, Clone)]
pub struct Mods {
    mods: HashMap<ModKind, ModState>,
}

impl Mods {
    /// A modifier key goes down.
    pub fn mod_down(&mut self, kind: ModKind, code: u32) -> Vec<Ev> {
        if let Some(s) = self.mods.get_mut(&kind) {
            // Down in the seat already (held, or latched).
            s.fingers += 1;
            if s.latched && s.fingers == 1 {
                s.unlatch = true;
            }
            return Vec::new();
        }
        self.mods.insert(
            kind,
            ModState { seat_code: code, fingers: 1, used: false, unlatch: false, latched: false },
        );
        vec![Ev::Press(code)]
    }

    /// A modifier key comes up.
    pub fn mod_up(&mut self, kind: ModKind, _code: u32) -> Vec<Ev> {
        let Some(s) = self.mods.get_mut(&kind) else {
            return Vec::new();
        };
        if s.fingers == 0 {
            return Vec::new();
        }
        s.fingers -= 1;
        if s.fingers > 0 {
            // Its other key is still held.
            return Vec::new();
        }
        if s.unlatch || s.used || s.latched {
            let code = s.seat_code;
            self.mods.remove(&kind);
            return vec![Ev::Release(code)];
        }
        // Tapped alone: it stays down for the next key.
        s.latched = true;
        Vec::new()
    }

    /// Any other key goes down.
    pub fn key_down(&mut self, code: u32) -> Vec<Ev> {
        for s in self.mods.values_mut().filter(|s| s.fingers > 0) {
            s.used = true;
            s.unlatch = false;
        }
        vec![Ev::Press(code)]
    }

    /// Any other key comes up: the latched modifiers it was typed with are
    /// let go after it.
    pub fn key_up(&mut self, code: u32) -> Vec<Ev> {
        let mut out = vec![Ev::Release(code)];
        let mut gone: Vec<ModKind> =
            self.mods.iter().filter(|(_, s)| s.latched && s.fingers == 0).map(|(k, _)| *k).collect();
        gone.sort();
        for kind in gone {
            if let Some(s) = self.mods.remove(&kind) {
                out.push(Ev::Release(s.seat_code));
            }
        }
        out
    }

    /// Every modifier let go (laptop mode ends, the touches are cancelled).
    pub fn release_all(&mut self) -> Vec<Ev> {
        let mut codes: Vec<u32> = self.mods.values().map(|s| s.seat_code).collect();
        codes.sort_unstable();
        self.mods.clear();
        codes.into_iter().map(Ev::Release).collect()
    }

    /// Whether a modifier is in force (held or latched).
    pub fn active(&self, kind: ModKind) -> bool {
        self.mods.contains_key(&kind)
    }

    /// The latched modifiers, sorted.
    pub fn latched(&self) -> Vec<ModKind> {
        let mut out: Vec<ModKind> = self.mods.iter().filter(|(_, s)| s.latched).map(|(k, _)| *k).collect();
        out.sort();
        out
    }
}

/// How much faster than the finger the pointer goes at a finger speed of
/// `speed` logical px per ms: slow is precise, fast crosses the desk.
pub fn accel(speed: f64) -> f64 {
    (0.75 + 0.9 * speed).clamp(0.75, 2.6)
}

/// The pointer's base gain on the internal desk (pointer px per finger
/// px, before [`accel`]).
pub const GAIN: f64 = 1.5;

/// A key as the shell draws its label.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct KeySummary {
    /// Its id.
    pub id: &'static str,
    /// Its cap (panel-local logical px).
    pub x: f64,
    /// Top.
    pub y: f64,
    /// Width.
    pub w: f64,
    /// Height.
    pub h: f64,
    /// Its hit cell (panel-local logical px): x, y, w, h.
    pub cell: [f64; 4],
    /// Its label.
    pub label: String,
    /// Its label shifted (empty: the same, or none).
    pub shift: String,
    /// What it types with AltGr (drawn small; empty: nothing else).
    pub altgr: String,
    /// What it types with the Fn layer held (drawn small; empty: itself).
    pub fnalt: String,
    /// `key`, `mod`, `exit`, `menu`, `fn`, `voice`, `deck`, `reset` or `ime`.
    pub kind: &'static str,
}

/// One entry of the list of layouts as the shell draws its name.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MenuItemSummary {
    /// The layout (`de`): the shell names it.
    pub layout: String,
    /// Its variant.
    pub variant: String,
    /// In the list already.
    pub configured: bool,
    /// The one in force.
    pub active: bool,
    /// Its cap.
    pub x: f64,
    /// Top.
    pub y: f64,
    /// Width.
    pub w: f64,
    /// Height.
    pub h: f64,
}

/// The list of layouts as the shell gets it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MenuSummary {
    /// Its panel: x, y, w, h.
    pub rect: [f64; 4],
    /// The layouts.
    pub items: Vec<MenuItemSummary>,
}

fn r1(v: f64) -> f64 {
    (v * 10.0).round() / 10.0
}

fn rect4(rect: Rect) -> [f64; 4] {
    [r1(rect.x), r1(rect.y), r1(rect.w), r1(rect.h)]
}

impl MenuSummary {
    /// From a list of layouts.
    pub fn of(menu: &Menu) -> Self {
        MenuSummary {
            rect: [r1(menu.rect.x), r1(menu.rect.y), r1(menu.rect.w), r1(menu.rect.h)],
            items: menu
                .items
                .iter()
                .map(|i| MenuItemSummary {
                    layout: i.entry.layout.clone(),
                    variant: i.entry.variant.clone(),
                    configured: i.configured,
                    active: i.active,
                    x: r1(i.cap.x),
                    y: r1(i.cap.y),
                    w: r1(i.cap.w),
                    h: r1(i.cap.h),
                })
                .collect(),
        }
    }
}

/// The keyboard panel's layout as the shell gets it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct LayoutSummary {
    /// The panel's size it is for.
    pub w: f64,
    /// Height.
    pub h: f64,
    /// The layout in force (`de`), whose symbols the keys show.
    pub group: String,
    /// Its board is ISO.
    pub iso: bool,
    /// The keys.
    pub keys: Vec<KeySummary>,
    /// The touchpad: x, y, w, h (0s in the full deck).
    pub touchpad: [f64; 4],
    /// The candidate/accessory strip: x, y, w, h (0s in the compact deck).
    pub strip: [f64; 4],
    /// The recessed keyboard well: x, y, w, h.
    pub well: [f64; 4],
    /// The full deck's hardware chin: x, y, w, h (0s in the compact deck).
    pub chin: [f64; 4],
}

/// The label a key shows in layout `group` (a character key's symbols,
/// the right Alt key's name, the menu cell's layout in force).
pub fn labels_of(def: &KeyDef, group: Option<&GroupKeys>) -> (String, String, String) {
    match def.kind {
        Kind::Char => {
            let cap = group.and_then(|g| g.caps.get(&def.code)).cloned().unwrap_or_default();
            (cap.base, cap.shift, cap.altgr)
        }
        Kind::Menu => (group.map(|g| g.entry.short()).unwrap_or_default(), String::new(), String::new()),
        Kind::Mod(ModKind::AltGr) if group.is_some_and(|g| g.altgr) => {
            ("AltGr".into(), String::new(), String::new())
        }
        _ => (def.label.to_owned(), String::new(), String::new()),
    }
}

impl LayoutSummary {
    /// From a layout, with the symbols of layout `group`.
    pub fn of(layout: &Layout, group: Option<&GroupKeys>) -> Self {
        let has_fn = layout.keys.iter().any(|k| k.def.kind == Kind::Fn);
        LayoutSummary {
            w: r1(layout.size.0),
            h: r1(layout.size.1),
            group: group.map(|g| g.entry.layout.clone()).unwrap_or_default(),
            iso: layout.form.iso,
            keys: layout
                .keys
                .iter()
                .map(|k| {
                    let kind = match k.def.kind {
                        Kind::Mod(_) => "mod",
                        Kind::Exit => "exit",
                        Kind::Menu => "menu",
                        Kind::Fn => "fn",
                        Kind::Voice => "voice",
                        Kind::MouseLeft => "mouse_left",
                        Kind::MouseRight => "mouse_right",
                        Kind::Deck => "deck",
                        Kind::ResetMods => "reset",
                        Kind::Ime => "ime",
                        Kind::Char | Kind::Key => "key",
                    };
                    let (label, shift, altgr) = labels_of(&k.def, group);
                    KeySummary {
                        id: k.def.id,
                        x: r1(k.cap.x),
                        y: r1(k.cap.y),
                        w: r1(k.cap.w),
                        h: r1(k.cap.h),
                        cell: rect4(k.cell),
                        label,
                        shift,
                        altgr,
                        fnalt: if has_fn && matches!(k.def.kind, Kind::Char | Kind::Key) {
                            fn_label(k.def.code).to_owned()
                        } else {
                            String::new()
                        },
                        kind,
                    }
                })
                .collect(),
            touchpad: [
                r1(layout.touchpad.x),
                r1(layout.touchpad.y),
                r1(layout.touchpad.w),
                r1(layout.touchpad.h),
            ],
            strip: [r1(layout.strip.x), r1(layout.strip.y), r1(layout.strip.w), r1(layout.strip.h)],
            well: rect4(layout.well),
            chin: rect4(layout.chin),
        }
    }
}

/// Laptop mode as the event stream tells it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Summary {
    /// Laptop mode is on.
    pub on: bool,
    /// Who turned it on (`manual`, `auto`), while it is.
    pub origin: Option<Origin>,
    /// The setting: the laptop posture turns it on (`laptop_auto`).
    pub auto: bool,
    /// The setting: the keyboard panel when the posture does not say.
    pub keys_pref: String,
    /// The input deck in force (`full`, `touchpad`): the live one while
    /// on, the preference while off.
    pub deck: &'static str,
    /// The desk panel, while on.
    pub desk: Option<String>,
    /// The keyboard panel, while on.
    pub keys: Option<String>,
    /// The keyboard panel's layout, while on.
    pub layout: Option<LayoutSummary>,
    /// Shift is in force (held or latched).
    pub shift: bool,
    /// Caps Lock is on.
    pub caps: bool,
    /// AltGr is in force (the keys show their third symbol).
    pub altgr: bool,
    /// The Fn layer is held (the full deck's Fn key).
    #[serde(rename = "fn")]
    pub fn_held: bool,
    /// The latched modifiers.
    pub latched: Vec<ModKind>,
    /// The list of layouts, while it is up.
    pub menu: Option<MenuSummary>,
    /// A hardware pointer (a mouse, a trackpad) is plugged. Reported for
    /// diagnostics only: it never hides the deck or the virtual touchpad.
    pub ext_pointer: bool,
    /// A keyboard one can type on is plugged: the virtual deck is
    /// suspended and the panel is a normal workspace again.
    pub deck_suspended: bool,
    /// The screen-layout preference (`laptop_layout`).
    pub layout_pref: LayoutPref,
    /// The effective layout the rules resolve to (`mobile`,
    /// `virtual_input`, `dual_display`): the panel role map.
    pub effective: EffectiveLayout,
    /// A keyboard one can type on's availability (per-device
    /// classification, never the seat's keyboard capability).
    pub keyboard: Availability,
    /// A hardware pointer's availability.
    pub pointer: Availability,
    /// The panels' roles from the resolved layout (the `PanelRoleMap` —
    /// consumers read it here instead of deriving it).
    pub roles: PanelRoles,
    /// The panel-role revision in force (every transition bumps it).
    pub revision: u64,
    /// The last revision every lit panel presented: a consumer that
    /// needs "the new layout on both screens" waits for it to catch up.
    pub presented_revision: u64,
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kbdlayout::Entry;
    use std::collections::HashSet;

    #[test]
    fn every_row_is_fifteen_units() {
        for (iso, deck) in
            [false, true].into_iter().flat_map(|i| [Deck::Full, Deck::Touchpad].map(|d| (i, d)))
        {
            let rows = rows(Form { iso }, deck);
            let mut carried = 0.0;
            for row in &rows {
                let units: f64 = row.iter().map(|k| k.units).sum::<f64>() + carried;
                assert!((units - ROW_UNITS).abs() < 1e-9, "iso {iso}, {:?}: {units}", row[0].id);
                carried = row.iter().filter(|k| k.part == Part::Tall).map(|k| k.units).sum();
            }
            assert_eq!(rows.len(), ROW_COUNT);
        }
    }

    #[test]
    fn ids_are_unique_and_codes_are_set() {
        for iso in [false, true] {
            let mut ids = HashSet::new();
            for row in rows(Form { iso }, Deck::Full) {
                for k in row {
                    assert!(ids.insert(k.id), "{} twice", k.id);
                    match k.kind {
                        Kind::Exit | Kind::Fn | Kind::Deck | Kind::Ime => assert_eq!(k.code, 0),
                        _ => assert!(k.code > 0, "{}", k.id),
                    }
                }
            }
            assert_eq!(ids.contains("lsgt"), iso);
        }
        assert_eq!(char_codes().count(), 48);
    }

    #[test]
    fn the_keyboard_is_the_lower_panel_in_landscape() {
        assert_eq!(lower_panel((90, 90)), Some("DSI-2"));
        assert_eq!(lower_panel((270, 270)), Some("DSI-1"));
        assert_eq!(lower_panel((0, 0)), None);
        // Half way through duo-posed's pair of requests: not yet.
        assert_eq!(lower_panel((90, 0)), None);
        assert_eq!(panels("DSI-2", (270, 270)), ("DSI-2".into(), "DSI-1".into()));
        assert_eq!(panels("DSI-1", (90, 90)), ("DSI-1".into(), "DSI-2".into()));
        // Portrait: the user's choice.
        assert_eq!(panels("DSI-1", (0, 0)), ("DSI-2".into(), "DSI-1".into()));
        assert_eq!(panels("bogus", (0, 0)), ("DSI-1".into(), "DSI-2".into()));
    }

    #[test]
    fn the_posture_turns_it_on_and_off_only_when_it_may() {
        let mut auto = Auto::default();
        // Off in the settings: nothing.
        assert_eq!(auto.step(false, true, None), AutoStep::Nothing);
        // On: the posture turns it on, leaving it turns it off.
        assert_eq!(auto.step(true, true, None), AutoStep::TurnOn);
        assert_eq!(auto.step(true, true, Some(Origin::Auto)), AutoStep::Nothing);
        assert_eq!(auto.step(true, false, Some(Origin::Auto)), AutoStep::TurnOff);
        // Turned on by hand: the posture never turns it off.
        assert_eq!(auto.step(true, false, Some(Origin::Manual)), AutoStep::Nothing);
        // Turned off by hand in the posture: off until the posture is left.
        auto.user_off(true);
        assert_eq!(auto.step(true, true, None), AutoStep::Nothing);
        assert_eq!(auto.step(true, false, None), AutoStep::Nothing);
        assert_eq!(auto.step(true, true, None), AutoStep::TurnOn);
        // Turned off by hand elsewhere: nothing to remember.
        let mut auto = Auto::default();
        auto.user_off(false);
        assert_eq!(auto.step(true, true, None), AutoStep::TurnOn);
    }

    #[test]
    fn config_keys() {
        let mut c = Config::default();
        assert!(!c.auto);
        assert_eq!(c.keys, "DSI-2");
        assert_eq!(c.deck, Deck::Full, "the full keyboard is the default deck");
        c.set("laptop_auto", "on").unwrap();
        c.set("laptop_keys", "DSI-1").unwrap();
        c.set("laptop_deck", "touchpad").unwrap();
        c.set("laptop_layout", "input_deck").unwrap();
        assert_eq!(
            c,
            Config { auto: true, keys: "DSI-1".into(), deck: Deck::Touchpad, layout: LayoutPref::InputDeck }
        );
        assert!(c.set("laptop_auto", "yes").is_err());
        assert!(c.set("laptop_keys", "DP-1").is_err());
        assert!(c.set("laptop_deck", "both").is_err());
    }

    #[test]
    fn the_live_settings_are_kept_in_the_state_file() {
        let c = Config {
            auto: true,
            keys: "DSI-1".into(),
            deck: Deck::Touchpad,
            layout: LayoutPref::DualDisplay,
        };
        assert_eq!(c.state_text(), "auto on\nkeys DSI-1\ndeck touchpad\nlayout dual_display\n");
        assert_eq!(Config::default().with_state(&c.state_text()), c);
        // Junk and unknown lines change nothing.
        assert_eq!(Config::default().with_state("keys DP-1\nfoo bar\n\nauto maybe\n"), Config::default());
        // Missing lines keep the config file's.
        let file =
            Config { auto: true, keys: "DSI-2".into(), deck: Deck::Touchpad, layout: LayoutPref::Auto };
        assert_eq!(
            file.clone().with_state("keys DSI-1\n"),
            Config { auto: true, keys: "DSI-1".into(), deck: Deck::Touchpad, layout: LayoutPref::Auto }
        );
        // A state file from before the deck setting reads as the default.
        assert_eq!(Config::default().with_state("auto on\n"), Config { auto: true, ..Config::default() });
    }

    fn check_layout(l: &Layout, w: f64, h: f64) {
        for k in &l.keys {
            assert!(k.cap.w > 0.0 && k.cap.h > 0.0, "{}", k.def.id);
            assert!(k.cap.x >= k.cell.x && k.cap.x + k.cap.w <= k.cell.x + k.cell.w + 1e-9, "{}", k.def.id);
            assert!(k.cell.x >= 0.0 && k.cell.x + k.cell.w <= w + 1e-6, "{}", k.def.id);
            assert!(k.cell.y >= 0.0 && k.cell.y + k.cell.h <= h + 1e-6, "{}", k.def.id);
        }
        // No two cells overlap (the down arrow is under the up arrow).
        for (i, a) in l.keys.iter().enumerate() {
            for b in &l.keys[i + 1..] {
                let ox = (a.cell.x + a.cell.w).min(b.cell.x + b.cell.w) - a.cell.x.max(b.cell.x);
                let oy = (a.cell.y + a.cell.h).min(b.cell.y + b.cell.h) - a.cell.y.max(b.cell.y);
                assert!(ox <= 1e-6 || oy <= 1e-6, "{} and {} overlap", a.def.id, b.def.id);
            }
        }
    }

    #[test]
    fn landscape_has_the_keys_along_the_hinge_and_the_touchpad_below() {
        for iso in [false, true] {
            // A panel turned to landscape at scale 2.5.
            let l = layout(757.0, 538.0, Form { iso }, Deck::Touchpad, 2);
            assert_eq!(
                l.keys.len(),
                rows(Form { iso }, Deck::Touchpad).iter().map(|r| r.len()).sum::<usize>() + 9 // strip profiles/reset/menu/IME/exit + mouse buttons/mic
            );
            assert!((l.well.y - (MARGIN + STRIP_H + STRIP_GAP)).abs() < 1e-9);
            assert!(l.board.y >= l.well.y && l.board.y + l.board.h <= l.well.y + l.well.h + 1e-9);
            assert!((l.touchpad.y - (l.well.y + l.well.h + SPACING)).abs() < 1e-9);
            assert!(l.touchpad.y + l.touchpad.h <= 538.0);
            assert!(l.touchpad.h > 150.0 && l.touchpad.w > 300.0, "{:?}", l.touchpad);
            // Centred.
            assert!(((l.touchpad.x + l.touchpad.w / 2.0) - 757.0 / 2.0).abs() < 8.0);
            assert!(l.index_of("mouse_left").is_some());
            assert!(l.index_of("mouse_right").is_some());
            assert!(l.index_of("voice").is_some());
            check_layout(&l, 757.0, 538.0);
            // A letter about as wide as tall.
            let q = &l.keys[l.index_of("ad01").unwrap()];
            assert!((q.cell.w / q.cell.h - 1.0).abs() < 0.2, "{:?}", q.cell);
            // The F keys stay big enough for a finger.
            let f1 = &l.keys[l.index_of("f1").unwrap()];
            assert!(f1.cap.w >= 30.0, "{:?}", f1.cap);
        }
    }

    #[test]
    fn portrait_has_the_keys_at_the_bottom() {
        for iso in [false, true] {
            let l = layout(538.0, 757.0, Form { iso }, Deck::Touchpad, 1);
            assert!((l.board.y + l.board.h - (757.0 - MARGIN)).abs() < 1e-9);
            assert!(l.touchpad.y + l.touchpad.h <= l.board.y - SPACING + 1e-9);
            assert!(l.touchpad.h > 300.0);
            check_layout(&l, 538.0, 757.0);
            let a = &l.keys[l.index_of("ac01").unwrap()];
            assert!(a.cap.w >= 28.0 && a.cap.h >= 28.0, "{:?}", a.cap);
        }
    }

    #[test]
    fn the_iso_board_has_the_key_left_of_z_and_a_tall_enter() {
        let l = layout(757.0, 538.0, Form { iso: true }, Deck::Touchpad, 1);
        let enter = &l.keys[l.index_of("enter").unwrap()];
        let bksl = &l.keys[l.index_of("bksl").unwrap()];
        let ad12 = &l.keys[l.index_of("ad12").unwrap()];
        let ac11 = &l.keys[l.index_of("ac11").unwrap()];
        // Enter: two rows, at the right end of both letter rows.
        assert!((enter.cell.h - 2.0 * l.row_h).abs() < 1e-9);
        assert!((enter.cell.x + enter.cell.w - (l.board.x + l.board.w)).abs() < 1e-6);
        assert!((enter.cell.y - ad12.cell.y).abs() < 1e-9);
        // The ISO home row: ... ac11, the key that was backslash, Enter.
        assert!((bksl.cell.y - ac11.cell.y).abs() < 1e-9);
        assert!((bksl.cell.x - (ac11.cell.x + ac11.cell.w)).abs() < 1e-6);
        assert!((bksl.cell.x + bksl.cell.w - enter.cell.x).abs() < 1e-6);
        // Left of Z.
        let lsgt = &l.keys[l.index_of("lsgt").unwrap()];
        let z = &l.keys[l.index_of("ab01").unwrap()];
        assert!((lsgt.cell.x + lsgt.cell.w - z.cell.x).abs() < 1e-6);
        // A finger on Enter's lower half is on Enter.
        let (ex, _) = enter.cell.center();
        assert_eq!(l.key_at(ex, enter.cell.y + enter.cell.h * 0.75).map(|i| l.keys[i].def.id), Some("enter"));
        // ANSI: backslash above a wide Enter, no key left of Z.
        let l = layout(757.0, 538.0, Form { iso: false }, Deck::Touchpad, 1);
        assert!(l.index_of("lsgt").is_none());
        let enter = &l.keys[l.index_of("enter").unwrap()];
        let bksl = &l.keys[l.index_of("bksl").unwrap()];
        assert!(bksl.cell.y < enter.cell.y);
        assert!((enter.cell.h - l.row_h).abs() < 1e-9);
    }

    #[test]
    fn a_finger_hits_the_key_whose_cell_it_is_in() {
        let l = layout(757.0, 538.0, Form::default(), Deck::Touchpad, 2);
        let at = |id: &str| l.keys[l.index_of(id).unwrap()].cap.center();
        for id in [
            "ad01",
            "space",
            "enter",
            "shift_l",
            "f5",
            "up",
            "down",
            "left",
            "exit",
            "menu",
            "alt_r",
            "ime",
            "deck_touch",
            "deck_full",
            "reset_mods",
        ] {
            let (x, y) = at(id);
            assert_eq!(l.key_at(x, y).map(|i| l.keys[i].def.id), Some(id));
        }
        // The gap between q and w belongs to one of them.
        let q = &l.keys[l.index_of("ad01").unwrap()];
        let gap_x = q.cap.x + q.cap.w + GAP_COMPACT / 4.0;
        let hit = l.key_at(gap_x, q.cap.center().1).map(|i| l.keys[i].def.id);
        assert!(hit == Some("ad01") || hit == Some("ad02"), "{hit:?}");
        // Up and down share one cell, one above the other.
        let up = &l.keys[l.index_of("up").unwrap()];
        let down = &l.keys[l.index_of("down").unwrap()];
        assert_eq!((up.cell.x, up.cell.w), (down.cell.x, down.cell.w));
        assert!(down.cell.y >= up.cell.y + up.cell.h - 1e-9);
        // The touchpad is no key.
        let (tx, ty) = l.touchpad.center();
        assert_eq!(l.key_at(tx, ty), None);
        assert!(l.on_touchpad(tx, ty));
        // Nor is the palm rest beside it.
        assert_eq!(l.key_at(3.0, 530.0), None);
        assert!(!l.on_touchpad(3.0, 530.0));
    }

    #[test]
    fn a_held_modifier_works_with_the_next_key() {
        let mut m = Mods::default();
        assert_eq!(m.mod_down(ModKind::Ctrl, LEFTCTRL), vec![Ev::Press(LEFTCTRL)]);
        assert!(m.active(ModKind::Ctrl));
        assert_eq!(m.key_down(C), vec![Ev::Press(C)]);
        assert_eq!(m.key_up(C), vec![Ev::Release(C)]);
        // Used: it goes up with the finger.
        assert_eq!(m.mod_up(ModKind::Ctrl, LEFTCTRL), vec![Ev::Release(LEFTCTRL)]);
        assert!(!m.active(ModKind::Ctrl));
    }

    #[test]
    fn a_tapped_modifier_is_latched_for_one_key() {
        let mut m = Mods::default();
        assert_eq!(m.mod_down(ModKind::Shift, LEFTSHIFT), vec![Ev::Press(LEFTSHIFT)]);
        // Tapped alone: stays down.
        assert!(m.mod_up(ModKind::Shift, LEFTSHIFT).is_empty());
        assert_eq!(m.latched(), vec![ModKind::Shift]);
        assert!(m.active(ModKind::Shift));
        // The next key, then Shift lets go.
        assert_eq!(m.key_down(A), vec![Ev::Press(A)]);
        assert_eq!(m.key_up(A), vec![Ev::Release(A), Ev::Release(LEFTSHIFT)]);
        assert!(!m.active(ModKind::Shift));
        // The next one is lower case again.
        assert_eq!(m.key_down(B), vec![Ev::Press(B)]);
        assert_eq!(m.key_up(B), vec![Ev::Release(B)]);
    }

    #[test]
    fn a_latched_modifier_tapped_again_lets_go() {
        let mut m = Mods::default();
        m.mod_down(ModKind::Alt, LEFTALT);
        m.mod_up(ModKind::Alt, LEFTALT);
        assert!(m.active(ModKind::Alt));
        // The tap: nothing on the way down, the release on the way up.
        assert!(m.mod_down(ModKind::Alt, LEFTALT).is_empty());
        assert_eq!(m.mod_up(ModKind::Alt, LEFTALT), vec![Ev::Release(LEFTALT)]);
        assert!(!m.active(ModKind::Alt));
        assert!(m.release_all().is_empty());
        // AltGr is a kind of its own: latched next to a latched Alt.
        m.mod_down(ModKind::Alt, LEFTALT);
        m.mod_up(ModKind::Alt, LEFTALT);
        assert_eq!(m.mod_down(ModKind::AltGr, RIGHTALT), vec![Ev::Press(RIGHTALT)]);
        m.mod_up(ModKind::AltGr, RIGHTALT);
        assert_eq!(m.latched(), vec![ModKind::Alt, ModKind::AltGr]);
        assert_eq!(m.release_all(), vec![Ev::Release(LEFTALT), Ev::Release(RIGHTALT)]);
    }

    #[test]
    fn two_latched_modifiers_go_together_and_a_held_one_stays() {
        let mut m = Mods::default();
        m.mod_down(ModKind::Ctrl, LEFTCTRL);
        m.mod_up(ModKind::Ctrl, LEFTCTRL);
        m.mod_down(ModKind::Shift, LEFTSHIFT);
        m.mod_up(ModKind::Shift, LEFTSHIFT);
        assert_eq!(m.latched(), vec![ModKind::Shift, ModKind::Ctrl]);
        m.key_down(T);
        assert_eq!(m.key_up(T), vec![Ev::Release(T), Ev::Release(LEFTSHIFT), Ev::Release(LEFTCTRL)]);
        // Held across two keys: still down after both.
        m.mod_down(ModKind::Super, LEFTMETA);
        m.key_down(LEFT);
        assert_eq!(m.key_up(LEFT), vec![Ev::Release(LEFT)]);
        m.key_down(RIGHT);
        assert_eq!(m.key_up(RIGHT), vec![Ev::Release(RIGHT)]);
        assert!(m.active(ModKind::Super));
        assert_eq!(m.release_all(), vec![Ev::Release(LEFTMETA)]);
    }

    #[test]
    fn both_shift_keys_press_shift_once() {
        let mut m = Mods::default();
        assert_eq!(m.mod_down(ModKind::Shift, LEFTSHIFT), vec![Ev::Press(LEFTSHIFT)]);
        assert!(m.mod_down(ModKind::Shift, RIGHTSHIFT).is_empty());
        // The first goes up, the second holds it.
        assert!(m.mod_up(ModKind::Shift, LEFTSHIFT).is_empty());
        assert!(m.active(ModKind::Shift));
        assert_eq!(m.release_all(), vec![Ev::Release(LEFTSHIFT)]);
    }

    #[test]
    fn the_pointer_speeds_up_with_the_finger() {
        assert_eq!(accel(0.0), 0.75);
        assert!(accel(1.0) > accel(0.3));
        assert_eq!(accel(100.0), 2.6);
    }

    /// The board of a real keymap (xkeyboard-config's).
    fn board(layouts: &str) -> Board {
        let list = crate::kbdlayout::parse(layouts, "").unwrap();
        let names = crate::kbdlayout::names(&crate::config::Xkb::default(), &list);
        Board::compile(&names, &list).expect("the keymap compiles")
    }

    fn cap(g: &GroupKeys, code: u32) -> (&str, &str, &str) {
        let c = &g.caps[&code];
        (c.base.as_str(), c.shift.as_str(), c.altgr.as_str())
    }

    #[test]
    fn us_is_an_ansi_qwerty() {
        let b = board("us");
        let us = b.group(0).unwrap();
        assert_eq!(us.entry, Entry::new("us", ""));
        assert!(!us.form.iso, "US has no key of its own left of Z");
        assert!(!us.altgr, "US's right Alt is Alt");
        assert_eq!(cap(us, Q), ("q", "Q", ""));
        assert_eq!(cap(us, Y), ("y", "Y", ""));
        assert_eq!(cap(us, Z), ("z", "Z", ""));
        assert_eq!(cap(us, GRAVE), ("`", "~", ""));
        assert_eq!(cap(us, N2), ("2", "@", ""));
        assert_eq!(cap(us, SEMICOLON), (";", ":", ""));
        assert_eq!(cap(us, BACKSLASH), ("\\", "|", ""));
        let s = LayoutSummary::of(&layout(757.0, 538.0, us.form, Deck::Touchpad, 1), Some(us));
        let by_id = |id: &str| s.keys.iter().find(|k| k.id == id).unwrap().clone();
        assert_eq!(by_id("alt_r").label, "Alt");
        assert_eq!(by_id("ad01").label, "q");
        assert_eq!(s.group, "us");
    }

    #[test]
    fn hu_is_the_hungarian_iso_qwertz() {
        let b = board("hu");
        let hu = b.group(0).unwrap();
        assert!(hu.form.iso, "í left of Y");
        assert!(hu.altgr);
        // The digit row: 0 ... 9 ö ü ó.
        assert_eq!(cap(hu, GRAVE).0, "0");
        assert_eq!(cap(hu, N1), ("1", "'", "~"));
        assert_eq!(cap(hu, N9), ("9", ")", "´"));
        assert_eq!(cap(hu, N0), ("ö", "Ö", "˝"), "AltGr + ö is the dead double acute");
        assert_eq!(cap(hu, MINUS).0, "ü");
        assert_eq!(cap(hu, EQUAL).0, "ó");
        // QWERTZ, ő ú right of P.
        assert_eq!(cap(hu, Y).0, "z");
        assert_eq!(cap(hu, Z).0, "y");
        assert_eq!(cap(hu, LEFTBRACE).0, "ő");
        assert_eq!(cap(hu, RIGHTBRACE).0, "ú");
        // é á right of L, ű next to them (the ISO key left of Enter).
        assert_eq!(cap(hu, SEMICOLON).0, "é");
        assert_eq!(cap(hu, APOSTROPHE).0, "á");
        assert_eq!(cap(hu, BACKSLASH).0, "ű");
        assert_eq!(cap(hu, KEY_102ND), ("í", "Í", "<"));
        assert_eq!(cap(hu, V).2, "@");
        assert_eq!(cap(hu, SLASH), ("-", "_", "*"));
        let s = LayoutSummary::of(&layout(757.0, 538.0, hu.form, Deck::Touchpad, 2), Some(hu));
        let by_id = |id: &str| s.keys.iter().find(|k| k.id == id).unwrap().clone();
        assert_eq!(by_id("menu").label, "HU");
        assert_eq!(by_id("alt_r").label, "AltGr"); // Right Alt is a normal Linux Alt/AltGr key
        assert_eq!(by_id("lsgt").label, "í");
        assert!(s.iso);
    }

    #[test]
    fn de_is_the_german_iso_qwertz_with_dead_keys() {
        let b = board("de");
        let de = b.group(0).unwrap();
        assert!(de.form.iso);
        assert!(de.altgr);
        assert_eq!(cap(de, Y).0, "z");
        assert_eq!(cap(de, MINUS).0, "ß");
        assert_eq!(cap(de, LEFTBRACE).0, "ü");
        assert_eq!(cap(de, SEMICOLON).0, "ö");
        assert_eq!(cap(de, APOSTROPHE).0, "ä");
        // Dead keys shown as their accents.
        assert_eq!(cap(de, GRAVE).0, "^");
        assert_eq!(cap(de, EQUAL).0, "´");
        assert_eq!(cap(de, KEY_102ND), ("<", ">", "|"));
        assert_eq!(cap(de, Q).2, "@");
        assert_eq!(cap(de, E).2, "€");
    }

    #[test]
    fn two_layouts_are_two_groups() {
        let b = board("de,us");
        assert_eq!(b.groups.len(), 2);
        assert_eq!(b.group(0).unwrap().entry.layout, "de");
        assert!(b.group(0).unwrap().form.iso);
        let us = b.group(1).unwrap();
        assert_eq!(us.entry.layout, "us");
        assert!(!us.form.iso, "the US group borrows de's key left of Z: still ANSI");
        assert_eq!(cap(us, Y).0, "y");
        // The other way round too.
        // Past the end: the first.
        assert_eq!(b.group(7).unwrap().entry.layout, "de");
        let b = board("us,de");
        assert!(!b.group(0).unwrap().form.iso);
        assert!(b.group(1).unwrap().form.iso);
        assert_eq!(cap(b.group(1).unwrap(), KEY_102ND).0, "<");
    }

    #[test]
    fn the_layout_list_offers_the_configured_ones_then_common_ones() {
        let l = layout(757.0, 538.0, Form::default(), Deck::Touchpad, 2);
        let configured = vec![Entry::new("de", ""), Entry::new("us", "")];
        let m = menu(&l, &configured, 1);
        let names: Vec<&str> = m.items.iter().map(|i| i.entry.layout.as_str()).collect();
        assert_eq!(names, ["de", "us", "gb", "es", "fr", "it", "pl"]);
        assert!(m.items[1].active && m.items[1].configured && !m.items[0].active);
        assert!(!m.items[2].configured);
        // Over the keys, above the bottom row, on whole rows, every entry
        // inside it.
        let space = &l.keys[l.index_of("space").unwrap()];
        assert!(m.rect.y + m.rect.h <= space.cell.y + 1e-6);
        let rows_up = (space.cell.y - m.rect.y) / l.row_h;
        assert!((rows_up - rows_up.round()).abs() < 1e-6, "{rows_up}");
        assert!(m.rect.y >= l.board.y - 1e-6);
        for item in &m.items {
            assert!(item.cell.x >= m.rect.x && item.cell.x + item.cell.w <= m.rect.x + m.rect.w + 1e-6);
            assert!(item.cell.y >= m.rect.y && item.cell.y + item.cell.h <= m.rect.y + m.rect.h + 1e-6);
            assert!(item.cap.w > 100.0 && item.cap.h > 30.0);
        }
        let (x, y) = m.items[3].cap.center();
        assert_eq!(m.item_at(x, y), Some(3));
        assert_eq!(m.item_at(m.rect.x + 1.0, m.rect.y + 1.0), None);
        // Full (four layouts): only those.
        let four: Vec<Entry> = ["us", "de", "fr", "pl"].iter().map(|n| Entry::new(n, "")).collect();
        assert_eq!(menu(&l, &four, 0).items.len(), 4);
        // Portrait fits too.
        let p = layout(538.0, 757.0, Form::default(), Deck::Touchpad, 2);
        let m = menu(&p, &configured, 0);
        assert!(m.rect.y >= p.board.y - 1e-6 && m.rect.x >= 0.0 && m.rect.x + m.rect.w <= 538.0);
    }

    #[test]
    fn the_menu_cell_exists_only_with_several_layouts() {
        // One layout has nothing to pick: no opener, and the room goes to
        // the input-method cell. Two or more: one selector (the strip's
        // left cell, the layout in force on it).
        for iso in [false, true] {
            let one = layout(757.0, 538.0, Form { iso }, Deck::Touchpad, 1);
            assert!(one.index_of("menu").is_none());
            let several = layout(757.0, 538.0, Form { iso }, Deck::Touchpad, 2);
            let menu = &several.keys[several.index_of("menu").unwrap()];
            let ime = &several.keys[several.index_of("ime").unwrap()];
            assert_eq!(menu.def.kind, Kind::Menu);
            assert!(menu.cell.x + menu.cell.w <= ime.cell.x + 1e-6);
            let one_ime = &one.keys[one.index_of("ime").unwrap()];
            assert_eq!(one_ime.cell.x, ime.cell.x, "the WowType pill keeps zero visual jump");
            check_layout(&one, 757.0, 538.0);
            check_layout(&several, 757.0, 538.0);
        }
    }

    #[test]
    fn glyphs_of_dead_and_odd_symbols() {
        assert_eq!(glyph(xkb::Keysym::NoSymbol), "");
        assert_eq!(glyph(xkb::Keysym::dead_acute), "´");
        assert_eq!(glyph(xkb::Keysym::dead_doubleacute), "˝");
        assert_eq!(glyph(xkb::Keysym::odoubleacute), "ő");
        assert_eq!(glyph(xkb::Keysym::Return), "");
        assert_eq!(glyph(xkb::Keysym::EuroSign), "€");
    }

    #[test]
    fn the_shell_gets_every_key() {
        let b = board("hu");
        let s = LayoutSummary::of(&layout(757.0, 538.0, Form { iso: true }, Deck::Touchpad, 2), b.group(0));
        assert_eq!(
            s.keys.len(),
            rows(Form { iso: true }, Deck::Touchpad).iter().map(|r| r.len()).sum::<usize>() + 9 // strip profiles/reset/menu/IME/exit + mouse buttons/mic
        );
        assert_eq!(s.keys.iter().filter(|k| k.kind == "mod").count(), 6);
        assert_eq!(s.keys.iter().filter(|k| k.kind == "voice").count(), 1);
        assert_eq!(s.keys.iter().filter(|k| k.kind == "menu").count(), 1);
        assert_eq!(s.keys.iter().filter(|k| k.kind == "ime").count(), 1);
        assert_eq!(s.keys.iter().filter(|k| k.kind == "deck").count(), 2);
        assert_eq!(s.keys.iter().find(|k| k.id == "deck_touch").unwrap().label, "触控板");
        assert_eq!(s.keys.iter().find(|k| k.id == "deck_full").unwrap().label, "全键盘");
        assert_eq!(s.keys.iter().filter(|k| k.kind == "reset").count(), 1);
        let json = serde_json::to_value(&s).unwrap();
        assert_eq!(json["keys"][0]["id"], "esc");
        assert_eq!(json["touchpad"].as_array().unwrap().len(), 4);
        let ae10 = s.keys.iter().find(|k| k.id == "ae10").unwrap();
        assert_eq!((ae10.label.as_str(), ae10.shift.as_str(), ae10.altgr.as_str()), ("ö", "Ö", "˝"));
        assert_eq!(serde_json::to_value(ModKind::AltGr).unwrap(), "altgr");
    }

    #[test]
    fn v31_rows_are_thirty_columns_and_the_compact_pad_is_flanked() {
        let expected: [&[f64]; 6] = [
            &[3.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 3.0],
            &[2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 4.0],
            &[3.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 3.0],
            &[4.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 4.0],
            &[5.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 5.0],
            &[3.0, 3.0, 3.0, 12.0, 3.0, 2.0, 2.0, 0.0, 2.0],
        ];
        let ansi = rows(Form::default(), Deck::Touchpad);
        for (row, spans) in ansi.iter().zip(expected) {
            let actual: Vec<f64> = row.iter().map(|k| k.units).collect();
            assert_eq!(actual, spans);
            assert!((actual.iter().sum::<f64>() - 30.0).abs() < 1e-9);
        }
        // ISO keeps the same outer grid: its tall Enter's three columns
        // continue into the home row, so that row's own keys span 27.
        let iso = rows(Form { iso: true }, Deck::Touchpad);
        assert!((iso[2].iter().map(|k| k.units).sum::<f64>() - 30.0).abs() < 1e-9);
        assert!((iso[3].iter().map(|k| k.units).sum::<f64>() - 27.0).abs() < 1e-9);
        assert!((iso[4].iter().map(|k| k.units).sum::<f64>() - 30.0).abs() < 1e-9);
        let l = layout(757.0, 538.0, Form::default(), Deck::Touchpad, 1);
        for id in ["mouse_left", "mouse_right"] {
            let i = l.index_of(id).unwrap();
            assert!(l.keys[i].cap.w <= 46.0 && l.keys[i].cap.h <= 46.0, "{} not circular-sized", id);
        }
        let voice = &l.keys[l.index_of("voice").unwrap()];
        assert!(voice.cap.w > voice.cap.h && voice.cap.w <= 66.0 && voice.cap.h <= 56.0, "{:?}", voice.cap);
        assert!(voice.cell.w >= 70.0 && voice.cell.h >= 66.0, "voice hit too small: {:?}", voice.cell);
        assert!(voice.cell.x >= l.touchpad.x + l.touchpad.w - 1e-9, "voice hit overlaps pad");
        assert!(voice.cell.contains(voice.cap.x + voice.cap.w / 2.0, voice.cap.y + voice.cap.h / 2.0));
        let left = &l.keys[l.index_of("mouse_left").unwrap()].cell;
        let right = &l.keys[l.index_of("mouse_right").unwrap()].cell;
        assert!(left.x + left.w <= l.touchpad.x + 1e-9);
        assert!(right.x + right.w <= l.touchpad.x + 1e-9);
        assert!(l.touchpad.w > 300.0);
    }

    #[test]
    fn the_full_keyboard_sits_at_the_bottom_in_laptop_proportions() {
        for iso in [false, true] {
            // A Surface Duo 1 panel: 1350 x 1800 at scale 2.25.
            let l = layout(800.0, 600.0, Form { iso }, Deck::Full, 1);
            // No touchpad at all: no surface, no touch region.
            assert_eq!(l.touchpad.w, 0.0);
            assert!(!l.on_touchpad(400.0, 550.0));
            // The strip stays at the top, the chin at the bottom, and the
            // constrained keywell is centred in the stage rather than being
            // stretched to the chin.
            assert!((l.strip.y - MARGIN).abs() < 1e-9);
            assert!((l.strip.h - 24.0).abs() < 1e-9);
            assert!((l.chin.h - CHIN_H).abs() < 1e-9);
            assert!(l.well.y >= l.strip.y + l.strip.h + STRIP_GAP - 1e-9);
            assert!(l.board.y >= l.well.y && l.board.y + l.board.h <= l.well.y + l.well.h + 1e-9);
            assert!(l.well.y + l.well.h <= l.chin.y - STRIP_GAP + 1e-9);
            assert!(l.board.y > l.strip.y + l.strip.h + STRIP_GAP);
            assert!(l.board.y + l.board.h < l.chin.y - STRIP_GAP);
            let above = l.board.y - (l.strip.y + l.strip.h + STRIP_GAP);
            let below = l.chin.y - STRIP_GAP - (l.board.y + l.board.h);
            assert!((above - below).abs() < 1e-6, "above {above} below {below}");
            assert!((l.strip.w - (800.0 - 2.0 * MARGIN)).abs() < 1e-9);
            check_layout(&l, 800.0, 600.0);
            // The spec's proportions: the letter rows follow the key width's
            // near-square ratio instead of filling all vertical room.
            let qcell = &l.keys[l.index_of("ad01").unwrap()].cell;
            let cell_ratio = qcell.h / qcell.w;
            assert!((1.10..=1.20).contains(&cell_ratio), "ratio {cell_ratio} cell {:?}", qcell);
            let qcap0 = &l.keys[l.index_of("ad01").unwrap()].cap;
            let cap_ratio = qcap0.h / qcap0.w;
            assert!((cap_ratio - FULL_KEY_ASPECT).abs() < 0.01, "cap ratio {cap_ratio} cap {:?}", qcap0);
            let esc = &l.keys[l.index_of("esc").unwrap()];
            assert!(
                (esc.cell.h - ((l.row_h - GAP_FULL) * F_ROW_RATIO + GAP_FULL)).abs() < 1e-9,
                "{:?}",
                esc.cell
            );
            let one = &l.keys[l.index_of("ae01").unwrap()];
            assert!((one.cell.y - (esc.cell.y + esc.cell.h)).abs() < 1e-9);
            let q = &l.keys[l.index_of("ad01").unwrap()];
            assert!(q.cap.w >= 44.0 && q.cap.w <= 60.0, "{:?}", q.cap);
            // V3.1 has no Fn or Right Ctrl cap; right Alt is a normal
            // Linux Alt/AltGr key and the chin owns Home/End and volume.
            assert!(l.index_of("fn").is_none());
            assert!(l.index_of("ctrl_r").is_none());
            assert_eq!(l.keys[l.index_of("alt_r").unwrap()].def.kind, Kind::Mod(ModKind::AltGr));
            assert_eq!(l.keys[l.index_of("chin_home").unwrap()].def.code, HOME);
            assert_eq!(l.keys[l.index_of("chin_end").unwrap()].def.code, END);
            assert_eq!(l.keys[l.index_of("vol_down").unwrap()].def.code, VOLUMEDOWN);
            assert_eq!(l.keys[l.index_of("vol_up").unwrap()].def.code, VOLUMEUP);
            assert_eq!(l.keys[l.index_of("touchpad_call").unwrap()].def.kind, Kind::Deck);
        }
    }

    #[test]
    fn the_profiles_have_the_approved_coupled_key_heights() {
        let a = layout(800.0, 600.0, Form::default(), Deck::Touchpad, 1);
        let b = layout(800.0, 600.0, Form::default(), Deck::Full, 1);
        let qa = &a.keys[a.index_of("ad01").unwrap()].cap;
        let qb = &b.keys[b.index_of("ad01").unwrap()].cap;
        let growth = qb.h / qa.h;
        assert!((1.30..=1.35).contains(&growth), "B/A growth {growth}: A {:?} B {:?}", qa, qb);
        assert!((1.12..=1.18).contains(&(qb.h / qb.w)), "B cap aspect {:?}", qb);
        let fa = &a.keys[a.index_of("f1").unwrap()].cap;
        let fb = &b.keys[b.index_of("f1").unwrap()].cap;
        assert!((fa.h / qa.h - F_ROW_RATIO).abs() < 0.02, "A F ratio {:?}", fa);
        assert!((fb.h / qb.h - F_ROW_RATIO).abs() < 0.02, "B F ratio {:?}", fb);
        assert_eq!(a.strip.h, 24.0);
        assert_eq!(b.strip.h, 24.0);
        assert_eq!(b.chin.h, CHIN_H);
    }

    #[test]
    fn the_chin_controls_have_finger_sized_hit_cells() {
        let l = layout(800.0, 600.0, Form::default(), Deck::Full, 1);
        for id in ["chin_home", "chin_end", "vol_down", "vol_up", "touchpad_call", "voice"] {
            let key = &l.keys[l.index_of(id).unwrap()];
            assert_eq!((key.cell.y, key.cell.h), (l.chin.y, l.chin.h), "{id}");
            assert!(key.cap.h < key.cell.h, "{id}");
        }
        // A finger high or low in the chin, but in a control's column, is
        // still on that control; the pill-sized visual is not the whole target.
        assert_eq!(l.key_at(145.0, 540.0).map(|i| l.keys[i].def.id), Some("vol_down"));
        assert_eq!(l.key_at(145.0, 590.0).map(|i| l.keys[i].def.id), Some("vol_down"));
        // The four-pixel gaps in the left cluster belong to the neighbours
        // half and half rather than being dead strips.
        assert_eq!(l.key_at(65.9, 566.0).map(|i| l.keys[i].def.id), Some("chin_home"));
        assert_eq!(l.key_at(66.0, 566.0).map(|i| l.keys[i].def.id), Some("chin_end"));
        assert_eq!(l.key_at(165.9, 566.0).map(|i| l.keys[i].def.id), Some("vol_down"));
        assert_eq!(l.key_at(166.0, 566.0).map(|i| l.keys[i].def.id), Some("vol_up"));
        // The empty chin between the left cluster and the centred summon
        // pill remains inert: only the controls' own columns grow.
        assert_eq!(l.key_at(260.0, 566.0), None);
        check_layout(&l, 800.0, 600.0);
    }

    #[test]
    fn the_full_keyboard_in_portrait() {
        let l = layout(600.0, 800.0, Form::default(), Deck::Full, 1);
        assert_eq!(l.touchpad.w, 0.0);
        // The same top-strip/centred-keywell/bottom-chin structure applies.
        assert!((l.strip.y - MARGIN).abs() < 1e-9);
        assert!(l.board.y > l.strip.y + l.strip.h);
        assert!(l.board.y + l.board.h < 800.0 - CHIN_H);
        check_layout(&l, 600.0, 800.0);
    }

    #[test]
    fn the_compact_deck_uses_the_v31_coupled_geometry() {
        // The touchpad deck uses V3.1's compact coupled rows; its toolbar
        // (the strip, with the exit affordance) stays in the same top band.
        let l = layout(800.0, 600.0, Form::default(), Deck::Touchpad, 2);
        assert!(l.touchpad.h > 100.0);
        assert!((l.strip.y - MARGIN).abs() < 1e-9);
        assert!((l.strip.h - STRIP_H).abs() < 1e-9);
        assert!((STRIP_H - 24.0).abs() < 1e-9);
        assert!((l.well.y - (l.strip.y + l.strip.h + STRIP_GAP)).abs() < 1e-9);
        assert!(l.board.y >= l.well.y && l.board.y + l.board.h <= l.well.y + l.well.h + 1e-9);
        assert!((l.touchpad.y - (l.well.y + l.well.h + SPACING)).abs() < 1e-9);
        let exit = &l.keys[l.index_of("exit").unwrap()];
        assert_eq!(exit.def.kind, Kind::Exit);
        assert_eq!(exit.cell.y, l.strip.y);
        assert!(exit.cell.y + exit.cell.h <= l.board.y + 1e-9);
        assert!(exit.cell.x + exit.cell.w <= l.strip.x + l.strip.w + 1e-9);
        // Small visual pills get the strip plus the non-key gap as a touch
        // target, but never overlap the first row's cells.
        let full = &l.keys[l.index_of("deck_full").unwrap()];
        assert_eq!(full.cell.y, l.strip.y);
        assert!(full.cell.h >= l.strip.h && full.cell.h <= l.strip.h + STRIP_GAP + 1e-9);
        assert!(full.cell.y + full.cell.h <= l.board.y + 1e-9);
        assert!(full.cap.h < full.cell.h);
        let edge_x = full.cap.x + full.cap.w + 1.5;
        assert_eq!(l.key_at(edge_x, full.cell.y + 1.0).map(|i| l.keys[i].def.id), Some("deck_full"));
        let deck_touch = &l.keys[l.index_of("deck_touch").unwrap()];
        let deck_full = &l.keys[l.index_of("deck_full").unwrap()];
        let reset = &l.keys[l.index_of("reset_mods").unwrap()];
        let ime = &l.keys[l.index_of("ime").unwrap()];
        assert_eq!(
            (deck_touch.def.kind, deck_full.def.kind, reset.def.kind, ime.def.kind),
            (Kind::Deck, Kind::Deck, Kind::ResetMods, Kind::Ime)
        );
        assert!(deck_touch.cell.x + deck_touch.cell.w < deck_full.cell.x);
        assert!(deck_full.cell.x + deck_full.cell.w < reset.cell.x);
        assert!(ime.cell.x + ime.cell.w < exit.cell.x);
        assert!(l.index_of("fn").is_none());
        let unit = (800.0 - 2.0 * MARGIN) / ROW_UNITS;
        let want_row_h = (unit * 2.0 - GAP_COMPACT) * COMPACT_KEY_ASPECT + GAP_COMPACT;
        assert!((l.row_h - want_row_h).abs() < 1e-9, "{} != {want_row_h}", l.row_h);
        check_layout(&l, 800.0, 600.0);
    }

    #[test]
    fn the_full_deck_has_every_desktop_key() {
        let l = layout(800.0, 600.0, Form::default(), Deck::Full, 1);
        for id in [
            "esc",
            "f1",
            "f12",
            "tlde",
            "ae10",
            "ae12",
            "backspace",
            "tab",
            "ad01",
            "ad12",
            "capslock",
            "ac01",
            "ac11",
            "enter",
            "shift_l",
            "ab01",
            "ab10",
            "shift_r",
            "ctrl_l",
            "super",
            "alt_l",
            "space",
            "alt_r",
            "left",
            "up",
            "down",
            "right",
            "delete",
            "chin_home",
            "chin_end",
        ] {
            assert!(l.index_of(id).is_some(), "{id} missing");
        }
        // V3.1 has no Fn key; the movement keys type themselves directly.
        assert!(l.index_of("fn").is_none());
        assert!(l.index_of("ctrl_r").is_none());
        let s = LayoutSummary::of(&l, None);
        let by_id = |id: &str| s.keys.iter().find(|k| k.id == id).unwrap();
        assert_eq!(by_id("up").fnalt, "");
        assert_eq!(by_id("ad01").fnalt, "");
        assert_eq!(s.strip.len(), 4);
        assert_eq!(s.touchpad, [0.0, 0.0, 0.0, 0.0]);
    }

    #[test]
    fn the_deck_is_named_and_parsed() {
        assert_eq!(Deck::parse("full"), Some(Deck::Full));
        assert_eq!(Deck::parse("touchpad"), Some(Deck::Touchpad));
        assert_eq!(Deck::parse("half"), None);
        assert_eq!(serde_json::to_value(Deck::Touchpad).unwrap(), "touchpad");
        assert_eq!(Deck::Full.name(), "full");
    }

    #[test]
    fn a_plugged_pointer_leaves_the_touchpad_deck_alone() {
        // The preference rules: a hardware pointer hides only the
        // touchpad deck; `full` has none to hide; unplugged, the
        // preference presents itself.
        assert_eq!(effective_deck(Deck::Touchpad, true), Deck::Touchpad);
        assert_eq!(effective_deck(Deck::Touchpad, false), Deck::Touchpad);
        assert_eq!(effective_deck(Deck::Full, true), Deck::Full);
        assert_eq!(effective_deck(Deck::Full, false), Deck::Full);
    }

    #[test]
    fn the_effective_layout_follows_the_rules() {
        type A = Availability;
        type E = EffectiveLayout;
        type L = LayoutPref;
        // (laptop on, laptop_layout, typing keyboard plugged) → layout.
        let cases: &[(bool, LayoutPref, Availability, EffectiveLayout)] = &[
            // A keyboard never turns the phone into a laptop: off is
            // mobile whatever is plugged, whatever the preference.
            (false, L::Auto, A::Absent, E::Mobile),
            (false, L::Auto, A::Present, E::Mobile),
            (false, L::Auto, A::Unknown, E::Mobile),
            (false, L::DualDisplay, A::Present, E::Mobile),
            (false, L::InputDeck, A::Absent, E::Mobile),
            // Auto: a keyboard one can type on gives both panels to the
            // desktop; none (or a classification that cannot say, failed
            // open so typing stays possible) keeps the input deck.
            (true, L::Auto, A::Absent, E::VirtualInput),
            (true, L::Auto, A::Unknown, E::VirtualInput),
            (true, L::Auto, A::Present, E::DualDisplay),
            // Forced dual display wins over the devices (the way out when
            // detection cannot tell), forced deck over a plugged keyboard.
            (true, L::DualDisplay, A::Absent, E::DualDisplay),
            (true, L::DualDisplay, A::Unknown, E::DualDisplay),
            (true, L::DualDisplay, A::Present, E::DualDisplay),
            (true, L::InputDeck, A::Present, E::VirtualInput),
            (true, L::InputDeck, A::Absent, E::VirtualInput),
            (true, L::InputDeck, A::Unknown, E::VirtualInput),
        ];
        for (on, pref, keyboard, want) in cases {
            assert_eq!(
                resolve_layout(*on, *pref, *keyboard),
                *want,
                "on={on} pref={} keyboard={keyboard:?}",
                pref.name()
            );
        }
        assert!(deck_present(E::VirtualInput));
        assert!(!deck_present(E::DualDisplay));
        assert!(!deck_present(E::Mobile));
    }

    #[test]
    fn the_virtual_touchpad_needs_only_the_deck_and_its_preference() {
        type A = Availability;
        type E = EffectiveLayout;
        let cases: &[(EffectiveLayout, Deck, Availability, bool)] = &[
            // Input deck with the `touchpad` preference and no hardware
            // pointer: the virtual touchpad is on the panel.
            (E::VirtualInput, Deck::Touchpad, A::Absent, true),
            // A pointer plugged: the virtual pad stays; they may be used
            // side by side (V3.1).
            (E::VirtualInput, Deck::Touchpad, A::Present, true),
            // Undecided: keep an input path.
            (E::VirtualInput, Deck::Touchpad, A::Unknown, true),
            // `full` has no touchpad part.
            (E::VirtualInput, Deck::Full, A::Absent, false),
            (E::VirtualInput, Deck::Full, A::Present, false),
            // No deck, no virtual touchpad anywhere.
            (E::DualDisplay, Deck::Touchpad, A::Absent, false),
            (E::DualDisplay, Deck::Touchpad, A::Present, false),
            (E::Mobile, Deck::Touchpad, A::Absent, false),
        ];
        for (layout, pref, pointer, want) in cases {
            assert_eq!(
                virtual_touchpad(*layout, *pref, *pointer),
                *want,
                "layout={} pref={} pointer={pointer:?}",
                layout.name(),
                pref.name()
            );
        }
    }

    #[test]
    fn the_osk_presents_by_the_resolved_layout() {
        type A = Availability;
        type E = EffectiveLayout;
        type O = OskPresentation;
        // (layout, keyboard, wanted, manual) → presentation.
        let cases: &[(EffectiveLayout, Availability, bool, bool, OskPresentation)] = &[
            // Mobile keeps the platform's own rules: a focused field or
            // the user asks, the OSK covers its output.
            (E::Mobile, A::Absent, false, false, O::Hidden),
            (E::Mobile, A::Present, true, false, O::Overlay),
            (E::Mobile, A::Absent, false, true, O::Overlay),
            // The input deck is the keyboard: a system OSK would be a
            // second one, whatever asks.
            (E::VirtualInput, A::Absent, false, false, O::InputDeck),
            (E::VirtualInput, A::Absent, true, false, O::InputDeck),
            (E::VirtualInput, A::Absent, false, true, O::InputDeck),
            // Dual display: a typing keyboard hides the OSK by itself
            // (even with a field asking) but never bars it — a manual
            // summon gets the focused-output overlay.
            (E::DualDisplay, A::Present, false, false, O::Hidden),
            (E::DualDisplay, A::Present, true, false, O::Hidden),
            (E::DualDisplay, A::Present, false, true, O::Overlay),
            (E::DualDisplay, A::Present, true, true, O::Overlay),
            // No (or undecided) keyboard in dual display: a focused field
            // summons it, so a forced layout keeps a way to type.
            (E::DualDisplay, A::Absent, true, false, O::Overlay),
            (E::DualDisplay, A::Unknown, true, false, O::Overlay),
            (E::DualDisplay, A::Absent, false, false, O::Hidden),
            (E::DualDisplay, A::Unknown, false, false, O::Hidden),
        ];
        for (layout, keyboard, wanted, manual, want) in cases {
            assert_eq!(
                osk_presentation(*layout, *keyboard, *wanted, *manual),
                *want,
                "layout={} keyboard={keyboard:?} wanted={wanted} manual={manual}",
                layout.name()
            );
        }
    }

    #[test]
    fn the_panels_take_their_roles() {
        let none = PanelRoles { primary: None, secondary: None, input_deck: None };
        assert_eq!(panel_roles(false, EffectiveLayout::Mobile, "DSI-1", "DSI-2"), none);
        // Laptop mode off is mobile even when a stale layout says else.
        assert_eq!(panel_roles(false, EffectiveLayout::DualDisplay, "DSI-1", "DSI-2"), none);
        assert_eq!(
            panel_roles(true, EffectiveLayout::VirtualInput, "DSI-1", "DSI-2"),
            PanelRoles { primary: Some("DSI-1".into()), secondary: None, input_deck: Some("DSI-2".into()) }
        );
        assert_eq!(
            panel_roles(true, EffectiveLayout::DualDisplay, "DSI-1", "DSI-2"),
            PanelRoles { primary: Some("DSI-1".into()), secondary: Some("DSI-2".into()), input_deck: None }
        );
        // The other way up (the posture picked DSI-1 for the keys): the
        // roles follow the names, never hardcoded DSI-2.
        assert_eq!(
            panel_roles(true, EffectiveLayout::DualDisplay, "DSI-2", "DSI-1"),
            PanelRoles { primary: Some("DSI-2".into()), secondary: Some("DSI-1".into()), input_deck: None }
        );
    }

    #[test]
    fn a_revision_presents_when_every_lit_panel_flipped() {
        // `n`: a panel's frames_presented; `lit`: still showing.
        let mut rev = Revision::default();
        rev.transition();
        rev.mark("DSI-1", 5);
        rev.mark("DSI-2", 9);
        assert_eq!(rev.current, 1);
        // One panel flipped: not yet.
        assert!(!rev.check(|name, mark| name == "DSI-1" && 6 > mark));
        assert_eq!(rev.presented, 0);
        // Both did: the revision is presented.
        assert!(rev.check(|name, mark| match name {
            "DSI-1" => 6 > mark,
            "DSI-2" => 10 > mark,
            _ => false,
        }));
        assert_eq!(rev.presented, 1);
        // Nothing new to publish after that.
        assert!(!rev.check(|_, _| true));
    }

    #[test]
    fn a_dark_panel_does_not_hold_the_revision() {
        let mut rev = Revision::default();
        rev.transition();
        rev.mark("DSI-1", 5);
        rev.mark("DSI-2", 9);
        // DSI-2 went dark: the caller's predicate answers satisfied for
        // it (!lit), so DSI-1's flip alone completes the revision.
        assert!(rev.check(|name, mark| match name {
            "DSI-1" => 6 > mark,
            "DSI-2" => true, // dark: satisfied at once
            _ => false,
        }));
        assert_eq!(rev.presented, 1);
    }

    #[test]
    fn a_newer_transition_replaces_the_marks() {
        let mut rev = Revision::default();
        rev.transition();
        rev.mark("DSI-1", 5);
        // A second transition before DSI-1 flipped: rev 1's wait is gone.
        rev.transition();
        rev.mark("DSI-1", 6);
        assert!(!rev.check(|name, mark| name == "DSI-1" && 6 > mark));
        assert_eq!(rev.presented, 0);
        // The frame that satisfies rev 2 (>6) publishes it — the stale
        // count of rev 1 never does.
        assert!(rev.check(|name, mark| name == "DSI-1" && 7 > mark));
        assert_eq!(rev.presented, 2);
    }

    #[test]
    fn nothing_to_wait_for_presents_at_once() {
        let mut rev = Revision::default();
        rev.transition();
        // No lit panel marked: presented follows current immediately.
        assert!(rev.check(|_, _| false));
        assert_eq!(rev.presented, 1);
    }

    #[test]
    fn the_layout_pref_is_named_and_parsed() {
        assert_eq!(LayoutPref::parse("auto"), Some(LayoutPref::Auto));
        assert_eq!(LayoutPref::parse("dual_display"), Some(LayoutPref::DualDisplay));
        assert_eq!(LayoutPref::parse("input_deck"), Some(LayoutPref::InputDeck));
        assert_eq!(LayoutPref::parse("dual"), Some(LayoutPref::DualDisplay));
        assert_eq!(LayoutPref::parse("split"), None);
        assert_eq!(serde_json::to_value(LayoutPref::DualDisplay).unwrap(), "dual_display");
        assert_eq!(LayoutPref::InputDeck.name(), "input_deck");
        assert_eq!(EffectiveLayout::VirtualInput.name(), "virtual_input");
    }

    #[test]
    fn the_layout_pref_rounds_through_config_and_state() {
        let mut config = Config::default();
        assert_eq!(config.layout, LayoutPref::Auto);
        config.set("laptop_layout", "dual_display").unwrap();
        assert_eq!(config.layout, LayoutPref::DualDisplay);
        assert!(config.set("laptop_layout", "sideways").is_err());
        // An old state file without the line keeps the default; a new one
        // round-trips (an older duo-wc skips a `layout` line it does not
        // know).
        let state = config.state_text();
        assert!(state.contains("layout dual_display"));
        let again = Config::default().with_state(&state);
        assert_eq!(again.layout, LayoutPref::DualDisplay);
        let old = Config::default().with_state("auto on\nkeys DSI-1\n");
        assert_eq!(old.layout, LayoutPref::Auto);
    }

    /// A dock session's whole arc at the policy level (P5): the roles and
    /// the deck follow the typing keyboard and the panels' turns only —
    /// an external display is never an input to either, so DP
    /// connect/disconnect, desk or mirror, changes nothing here.
    #[test]
    fn a_dock_session_keeps_the_roles_by_the_keyboard_and_the_panels() {
        type A = Availability;
        type E = EffectiveLayout;
        let roles = |layout| panel_roles(true, layout, "DSI-1", "DSI-2");

        // A USB-C dock plugged: a display on it (no input device) and a
        // mouse. Mouse-only never flips the layout or folds the virtual
        // touchpad; the deck keeps the whole chosen profile.
        let layout = resolve_layout(true, LayoutPref::Auto, A::Absent);
        assert_eq!(layout, E::VirtualInput);
        assert_eq!(roles(layout).input_deck.as_deref(), Some("DSI-2"));
        assert!(virtual_touchpad(layout, Deck::Touchpad, A::Absent));
        assert!(virtual_touchpad(layout, Deck::Touchpad, A::Present));

        // The dock's keyboard arrives: both panels' roles, the deck gone.
        // A display on the dock is no input to this: same before, same
        // after (there is no parameter for it to feed).
        let layout = resolve_layout(true, LayoutPref::Auto, A::Present);
        let docked = roles(layout);
        assert_eq!(layout, E::DualDisplay);
        assert_eq!(
            docked,
            PanelRoles { primary: Some("DSI-1".into()), secondary: Some("DSI-2".into()), input_deck: None }
        );

        // The phone turned the other way up (rotations 90,90 → 270,270):
        // the deck that DSI-2 was becomes DSI-1's job — the roles follow
        // `panels`, never the names.
        assert_eq!(lower_panel((90, 90)), Some("DSI-2"));
        assert_eq!(lower_panel((270, 270)), Some("DSI-1"));
        let (desk, keys) = panels("DSI-2", (270, 270));
        assert_eq!((desk.as_str(), keys.as_str()), ("DSI-2", "DSI-1"));
        let swapped = panel_roles(true, layout, &desk, &keys);
        assert_eq!(swapped.primary.as_deref(), Some("DSI-2"));
        assert_eq!(swapped.secondary.as_deref(), Some("DSI-1"));
        assert!(swapped.input_deck.is_none());

        // Suspend and resume: the keyboard removed while asleep is a
        // remove event now — the resolution is the same call again, and
        // the deck returns on whichever panel is the lower one.
        let layout = resolve_layout(true, LayoutPref::Auto, A::Absent);
        assert_eq!(layout, E::VirtualInput);
        let woken = panel_roles(true, layout, &desk, &keys);
        assert_eq!(woken.primary.as_deref(), Some("DSI-2"));
        assert_eq!(woken.input_deck.as_deref(), Some("DSI-1"));
        assert_eq!(osk_presentation(layout, A::Absent, false, false), OskPresentation::InputDeck);

        // And the display unplugged: still no input to the roles (the
        // same call gives the same answer; ext_scan never touches them).
        assert_eq!(panel_roles(true, layout, "DSI-1", "DSI-2").input_deck.as_deref(), Some("DSI-2"));

        // Mobile, the same dock: nothing here moves.
        assert_eq!(resolve_layout(false, LayoutPref::Auto, A::Present), E::Mobile);
        assert_eq!(panel_roles(false, E::Mobile, "DSI-1", "DSI-2").primary, None);
    }
}
