//! The physical input devices' registry: every libinput device that came
//! and what it counts as for the layout rules
//! ([`crate::laptop::resolve_layout`]) — a typing keyboard's and a
//! pointer's availabilities, classified per device node, never from the
//! seat's aggregated capabilities (a virtual keyboard client is not a
//! plugged keyboard).
//!
//! A device is a libinput device node (`event17`), filed with its facts:
//! its name, its bus (`input_device`'s bustype), its libinput device
//! group (the kernel nodes of one physical device share one: a wireless
//! receiver's keyboard and its consumer-control mouse are one device),
//! what it can do, and what the registry counted it for. The pen's
//! Bluetooth button never gets here (`crate::penbutton` takes it first),
//! nor do the seat's virtual devices (they are Wayland objects, not
//! libinput's).
//!
//! What a node counts as ([`Class`]):
//! - a typing keyboard (`Keyboard`): the keyboard capability and the
//!   letter, space and enter keys. The Duo's own key devices (power,
//!   volume, the headset jack's) are keyboards to libinput but cannot
//!   type and never count, nor does a device whose bus is the phone's
//!   (platform) or a virtual one's.
//! - a pointer (`Pointer`): the pointer capability, not the phone's own
//!   hardware, and not merely a keyboard's control collection — a
//!   composite device's "*Consumer Control*"/"*System Control*" node in
//!   a group that has an external keyboard node is its aux
//!   (`KeyboardAux`): media controls are not a mouse, so plugging in a
//!   receiver keyboard alone never hides the virtual touchpad. A real
//!   trackpad node of a keyboard combo (its name is the device's, not a
//!   control collection's) is a real pointer.
//! - `Unknown`: the keyboard capability is there but libinput cannot say
//!   what its keys are (`keyboard_has_key` failed): never silently
//!   counted as absent — the layout rules fail open on it.
//! - `Internal`, `Virtual`, `Other`: never counted.
//!
//! A node's pointer membership is re-evaluated when its group changes:
//! a composite's pointer node that came first counts until its typing
//! sibling arrives, and a typing node leaving un-auxes its siblings.

use std::collections::{BTreeMap, BTreeSet, HashMap};

use serde::Serialize;
use smithay::reexports::input::{self as libinput, AsRaw, DeviceCapability};
use tracing::info;

use crate::laptop::Availability;

/// evdev bustypes (linux/input.h).
const BUS_0: u32 = 0x00;
const BUS_USB: u32 = 0x03;
const BUS_BLUETOOTH: u32 = 0x05;
const BUS_VIRTUAL: u32 = 0x06;
const BUS_I8042: u32 = 0x11;
const BUS_HOST: u32 = 0x19;

/// evdev codes (linux/input-event-codes.h) a keyboard one can type on has.
pub(crate) const KEY_A: u32 = 30;
pub(crate) const KEY_Z: u32 = 44;
pub(crate) const KEY_SPACE: u32 = 57;
pub(crate) const KEY_ENTER: u32 = 28;

/// Whether a libinput device can type, as far as it can tell: `Some` of
/// true needs the keyboard capability and the letter, space and enter
/// keys; `Some` of false is every readable answer short of that (the
/// power key, the volume keys, a headset's buttons, a number pad); `None`
/// is libinput failing to read the keys (`keyboard_has_key`'s error) —
/// the registry's `Unknown`, never silently "cannot".
pub fn typing_state(keyboard: bool, has_key: impl Fn(u32) -> Option<bool>) -> Option<bool> {
    if !keyboard {
        return Some(false);
    }
    let mut any_missing = false;
    for key in [KEY_A, KEY_Z, KEY_SPACE, KEY_ENTER] {
        match has_key(key) {
            Some(false) => return Some(false),
            Some(true) => {}
            None => any_missing = true,
        }
    }
    if any_missing {
        None
    } else {
        Some(true)
    }
}

/// Where a device is plugged (its bustype).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Source {
    /// USB, a 2.4 GHz receiver's wire: a host's device.
    Usb,
    /// Bluetooth.
    Bluetooth,
    /// The phone itself (platform devices: gpio-keys, the PMIC's).
    Internal,
    /// A kernel-created virtual device (uinput's): software, not plugged.
    Virtual,
    /// Anything else (I2C, serio, SPI...).
    Other,
}

impl Source {
    /// The evdev bustype's kind.
    pub fn of(bustype: u32) -> Source {
        match bustype {
            BUS_USB => Source::Usb,
            BUS_BLUETOOTH => Source::Bluetooth,
            BUS_VIRTUAL => Source::Virtual,
            // BUS_0 is no host wire: platform drivers that never filled
            // a bustype in (the Duo 1's pm8941 keys, its headset jack).
            BUS_0 | BUS_I8042 | BUS_HOST => Source::Internal,
            _ => Source::Other,
        }
    }
}

/// What a node counts as for the layout rules.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Class {
    /// A keyboard one can type on: counted for the keyboard availability.
    Keyboard,
    /// A hardware pointer: counted for the pointer availability and taken
    /// as a seat pointer device.
    Pointer,
    /// A composite device's control collection in a group that has an
    /// external keyboard node: media controls, not a mouse — counted
    /// for neither.
    KeyboardAux,
    /// The phone's own hardware (the digitizer's collections, its key
    /// devices, its touchscreens): never external.
    Internal,
    /// A software device (uinput's): not plugged, never counted.
    Virtual,
    /// Counted for neither (a touchscreen's node, a pen's...).
    Other,
    /// The keyboard capability is there but its keys could not be read:
    /// not counted, but not absent either — the keyboard availability's
    /// `Unknown`.
    Unknown,
}

/// One libinput device's facts, as the registry sees them.
#[derive(Debug, Clone)]
pub struct Facts {
    /// The libinput sysname (`event17`).
    pub sysname: String,
    /// Its name.
    pub name: String,
    /// Its libinput device group: the kernel nodes of one physical
    /// device share it (0: none known — every node its own group).
    pub group: usize,
    /// Its bus.
    pub source: Source,
    /// Its vendor id.
    pub vendor: u32,
    /// Its product id.
    pub product: u32,
    /// Its USB interface index (`…/N-N.N:1.3/…` → 3), if the sysfs
    /// devpath shows one.
    pub iface: Option<u32>,
    /// libinput's keyboard capability.
    pub keyboard: bool,
    /// libinput's pointer capability.
    pub pointer: bool,
    /// Whether it can type, as far as libinput can tell
    /// ([`typing_state`]: `None` is the registry's `Unknown`).
    pub typing: Option<bool>,
    /// The phone's own hardware (the digitizer's collections:
    /// [`crate::pointer::is_builtin`]).
    pub builtin: bool,
}

/// A node's record: its facts and what they counted for.
#[derive(Debug, Clone)]
pub struct Record {
    /// The facts.
    pub f: Facts,
    /// What it counts as.
    pub class: Class,
    /// It counts toward the keyboard availability.
    pub keyboard_member: bool,
    /// It counts toward the pointer availability (a seat pointer device).
    pub pointer_member: bool,
}

/// What [`DeviceRegistry::add`] and [`DeviceRegistry::remove`] changed in
/// the counts (a composite's sibling re-classifying).
#[derive(Debug, Default)]
pub struct Changed {
    /// The node's own class (`add`'s; `remove` reports the dropped one).
    pub class: Option<Class>,
    /// Nodes newly counted as pointers (the seat takes them): sysname
    /// and name.
    pub pointer_added: Vec<(String, String)>,
    /// Nodes no longer counted (the seat drops them): sysname and name.
    pub pointer_removed: Vec<(String, String)>,
    /// Sibling nodes whose class a device-group re-eval moved
    /// (`regroup`): sysname and the new class — a typing node demoted
    /// to a pointer product's sideband stops being a hardware keyboard.
    pub reclassified: Vec<(String, Class)>,
    /// The keyboard availability moved (re-resolve, announce).
    pub keyboard_changed: bool,
    /// The pointer availability moved.
    pub pointer_changed: bool,
}

/// The registry: every libinput device node by sysname, and the device
/// groups' memberships.
#[derive(Default)]
pub struct DeviceRegistry {
    /// The live nodes, by sysname.
    records: BTreeMap<String, Record>,
    /// A device group's nodes (group → sysnames; group 0 is "no group"
    /// and never gets an entry).
    groups: HashMap<usize, BTreeSet<String>>,
}

/// Whether a pointer node's name is a composite device's control
/// collection's, not the device's own (the kernel names a keyboard's
/// media and system controls so; a real trackpad node keeps the
/// device's name).
fn aux_name(name: &str) -> bool {
    let lower = name.to_lowercase();
    lower.contains("consumer control") || lower.contains("system control")
}

impl DeviceRegistry {
    /// Whether a device group holds an external keyboard node besides
    /// `not`: a composite's control collections are its keyboard's aux.
    /// Group 0 is "no group": a node has no siblings to be aux to.
    fn group_has_keyboard(&self, group: usize, not: &str) -> bool {
        if group == 0 {
            return false;
        }
        self.groups.get(&group).into_iter().flatten().any(|sysname| {
            sysname != not
                && self
                    .records
                    .get(&sysname.clone())
                    .map(|r| {
                        r.f.keyboard
                            && !r.f.builtin
                            && r.f.source != Source::Internal
                            && r.f.source != Source::Virtual
                    })
                    .unwrap_or(false)
        })
    }

    /// Whether a node's pointer capability counts: it is a pointer, not
    /// the phone's own and not a software device, and not a keyboard's
    /// control collection ([`aux_name`]) of a composite that has an
    /// external keyboard node.
    fn pointer_member(&self, f: &Facts) -> bool {
        f.pointer
            && !f.builtin
            && f.source != Source::Internal
            && f.source != Source::Virtual
            && !(aux_name(&f.name) && self.group_has_keyboard(f.group, &f.sysname))
    }

    /// Whether a keyboard node is a pointer product's sideband: a
    /// pointer-primary device (a gaming mouse's macro keys) reports
    /// real keyboard collections, indistinguishable at the HID level —
    /// but the device group shows it: a pure-pointer node of the same
    /// vendor/product on a *lower* interface index, whose name the
    /// keyboard node carries verbatim ("Razer DeathAdder Essential") or
    /// with a collection suffix the kernel appended ("… Essential
    /// Keyboard"). The interface order is the tell: a real keyboard's
    /// typing collection sits on interface 0 (HID boot protocol), a
    /// mouse's sideband on a later one. A keyboard on a shared receiver
    /// (a Unifying dongle's "K270" beside its "M185") has its own
    /// product name and ids — and nodes without an interface index (a
    /// receiver's, a Bluetooth one's) can never demote.
    fn sideband_keyboard(&self, f: &Facts) -> bool {
        if f.group == 0 {
            return false;
        }
        self.groups.get(&f.group).into_iter().flatten().any(|sysname| {
            sysname != &f.sysname
                && self
                    .records
                    .get(&sysname.clone())
                    .map(|p| {
                        p.f.pointer
                            && !p.f.keyboard
                            && p.f.vendor == f.vendor
                            && p.f.product == f.product
                            && p.f.iface.is_some()
                            && f.iface.is_some()
                            && p.f.iface < f.iface
                            && (f.name == p.f.name || f.name.starts_with(format!("{} ", p.f.name).as_str()))
                    })
                    .unwrap_or(false)
        })
    }

    /// Whether a node counts toward the keyboard availability: it can
    /// type, is not the phone's own, is not a software device and is
    /// not a pointer product's sideband.
    fn keyboard_member(&self, f: &Facts) -> bool {
        f.typing == Some(true)
            && !f.builtin
            && f.source != Source::Internal
            && f.source != Source::Virtual
            && !self.sideband_keyboard(f)
    }

    /// What a node's facts count as (for the record and the stream).
    fn class(&self, f: &Facts) -> Class {
        if f.builtin || f.source == Source::Internal {
            Class::Internal
        } else if f.source == Source::Virtual {
            Class::Virtual
        } else if self.keyboard_member(f) {
            Class::Keyboard
        } else if f.keyboard && self.sideband_keyboard(f) {
            // A pointer product's keyboard collections (its macro
            // keys): it registers, it never counts — neither toward
            // the availability nor as an `Unknown`.
            Class::KeyboardAux
        } else if f.keyboard {
            Class::Unknown
        } else if self.pointer_member(f) {
            Class::Pointer
        } else if f.pointer {
            Class::KeyboardAux
        } else {
            Class::Other
        }
    }

    /// Re-file every node of `group` whose memberships or class the new
    /// facts would change (`changed`'s lists for the seat, its
    /// `reclassified` for a demoted or re-counted keyboard). Group 0 is
    /// "no group": no siblings exist.
    fn regroup(&mut self, group: usize, changed: &mut Changed) {
        let Some(sysnames) = self.groups.get(&group).cloned() else {
            return;
        };
        for sysname in sysnames {
            let Some((pointer, keyboard, class)) = self
                .records
                .get(&sysname)
                .filter(|r| {
                    self.pointer_member(&r.f) != r.pointer_member
                        || self.keyboard_member(&r.f) != r.keyboard_member
                        || self.class(&r.f) != r.class
                })
                .map(|r| (self.pointer_member(&r.f), self.keyboard_member(&r.f), self.class(&r.f)))
            else {
                continue;
            };
            let record = self.records.get_mut(&sysname).expect("checked above");
            if pointer != record.pointer_member {
                let name = record.f.name.clone();
                if pointer {
                    changed.pointer_added.push((sysname.clone(), name));
                } else {
                    changed.pointer_removed.push((sysname.clone(), name));
                }
            }
            if class != record.class {
                changed.reclassified.push((sysname.clone(), class));
            }
            record.pointer_member = pointer;
            record.keyboard_member = keyboard;
            record.class = class;
        }
    }

    /// A libinput device came ([`facts`] fills its record): file it and
    /// re-evaluate its group's pointer nodes (its typing node may make
    /// them the keyboard's aux — or an earlier sibling is a keyboard's
    /// aux already).
    pub fn add(&mut self, device: &libinput::Device) -> Changed {
        self.add_facts(facts(device))
    }

    /// A node's facts filed, as [`DeviceRegistry::add`] does (split for
    /// the tests).
    pub fn add_facts(&mut self, f: Facts) -> Changed {
        let before = (self.keyboard_availability(), self.pointer_availability());
        let mut changed = Changed::default();
        // A re-add (the sysname came back under us) files fresh.
        if self.records.remove(&f.sysname).is_some() {
            for members in self.groups.values_mut() {
                members.remove(&f.sysname);
            }
        }
        if f.group != 0 {
            self.groups.entry(f.group).or_default().insert(f.sysname.clone());
        }
        let record = Record {
            keyboard_member: self.keyboard_member(&f),
            pointer_member: self.pointer_member(&f),
            class: self.class(&f),
            f,
        };
        info!(
            device = %record.f.name, sysname = %record.f.sysname, class = ?record.class,
            source = ?record.f.source, "input device"
        );
        changed.class = Some(record.class);
        if record.pointer_member {
            changed.pointer_added.push((record.f.sysname.clone(), record.f.name.clone()));
        }
        let group = record.f.group;
        self.records.insert(record.f.sysname.clone(), record);
        // Its siblings' pointer memberships may change with it (a typing
        // node joining makes them the keyboard's aux).
        self.regroup(group, &mut changed);
        changed.keyboard_changed = before.0 != self.keyboard_availability();
        changed.pointer_changed = before.1 != self.pointer_availability();
        changed
    }

    /// A libinput device went: drop its record; the rest of its group
    /// re-evaluates (a typing node gone un-auxes its siblings).
    pub fn remove(&mut self, sysname: &str) -> Changed {
        let before = (self.keyboard_availability(), self.pointer_availability());
        let mut changed = Changed::default();
        let Some(record) = self.records.remove(sysname) else {
            return changed;
        };
        info!(device = %record.f.name, sysname, "input device gone");
        changed.class = Some(record.class);
        let group = record.f.group;
        if let Some(members) = self.groups.get_mut(&group) {
            members.remove(sysname);
            if members.is_empty() {
                self.groups.remove(&group);
            }
        }
        if record.pointer_member {
            changed.pointer_removed.push((sysname.to_owned(), record.f.name.clone()));
        }
        self.regroup(group, &mut changed);
        changed.keyboard_changed = before.0 != self.keyboard_availability();
        changed.pointer_changed = before.1 != self.pointer_availability();
        changed
    }

    /// The keyboard availability the layout rules read: a typing
    /// keyboard is there, else one we cannot classify makes it unknown,
    /// else none is.
    pub fn keyboard_availability(&self) -> Availability {
        if self.records.values().any(|r| r.keyboard_member) {
            Availability::Present
        } else if self.records.values().any(|r| r.class == Class::Unknown) {
            Availability::Unknown
        } else {
            Availability::Absent
        }
    }

    /// The pointer availability: a pointer device is counted or none is.
    pub fn pointer_availability(&self) -> Availability {
        if self.records.values().any(|r| r.pointer_member) {
            Availability::Present
        } else {
            Availability::Absent
        }
    }

    /// The registry for `get_state` (diagnostics: what is plugged and
    /// what it counts as).
    pub fn summary(&self) -> serde_json::Value {
        let list: Vec<serde_json::Value> = self
            .records
            .values()
            .map(|r| {
                serde_json::json!({
                    "sysname": r.f.sysname,
                    "name": r.f.name,
                    "source": r.f.source,
                    "class": r.class,
                    "ids": format!("{:04x}:{:04x}", r.f.vendor, r.f.product),
                    "keyboard": r.f.keyboard,
                    "pointer": r.f.pointer,
                })
            })
            .collect();
        serde_json::json!({
            "keyboard": self.keyboard_availability(),
            "pointer": self.pointer_availability(),
            "list": list,
        })
    }
}

/// The USB interface index the node hangs on, read off its sysfs
/// devpath (`…/usbN/N-N.N:1.3/0003:…/input/inputNN` → 3): the first
/// path component in `port:config.iface` shape. Anything else (uinput's
/// virtual path, a Bluetooth or SPI one, an unreadable link) is `None`.
fn usb_iface(sysname: &str) -> Option<u32> {
    let path = std::fs::canonicalize(format!("/sys/class/input/{sysname}/device")).ok()?;
    for comp in path.components() {
        let std::path::Component::Normal(s) = comp else { continue };
        let Some(s) = s.to_str() else { continue };
        let Some((port, config_iface)) = s.split_once(':') else { continue };
        // The port side is `N-N.N…`, the other `config.iface` — not a
        // HID device's `0003:vid:pid.xxxx`, which has no dash.
        if !port.contains('-') {
            continue;
        }
        return config_iface.rsplit('.').next()?.parse().ok();
    }
    None
}

/// A libinput device's [`Facts`].
pub fn facts(device: &libinput::Device) -> Facts {
    let keyboard = device.has_capability(DeviceCapability::Keyboard);
    Facts {
        sysname: device.sysname().to_owned(),
        name: device.name().into_owned(),
        group: device.device_group().as_raw() as usize,
        source: Source::of(device.id_bustype()),
        vendor: device.id_vendor(),
        product: device.id_product(),
        iface: usb_iface(device.sysname()),
        keyboard,
        pointer: device.has_capability(DeviceCapability::Pointer),
        typing: typing_state(keyboard, |key| device.keyboard_has_key(key).ok()),
        builtin: crate::pointer::is_builtin(&device.name(), device.id_vendor(), device.id_product()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A node's facts as a device of the test matrix has them.
    #[allow(clippy::too_many_arguments)]
    fn facts(
        sysname: &str,
        name: &str,
        group: usize,
        source: Source,
        keyboard: bool,
        pointer: bool,
        typing: Option<bool>,
        builtin: bool,
    ) -> Facts {
        Facts {
            sysname: sysname.into(),
            name: name.into(),
            group,
            source,
            vendor: 0,
            product: 0,
            iface: None,
            keyboard,
            pointer,
            typing,
            builtin,
        }
    }

    /// A typing keyboard's facts.
    fn keyboard(sysname: &str, name: &str, group: usize, source: Source) -> Facts {
        facts(sysname, name, group, source, true, false, Some(true), false)
    }

    /// A pointer device's facts.
    fn pointer(sysname: &str, name: &str, group: usize, source: Source) -> Facts {
        facts(sysname, name, group, source, false, true, Some(false), false)
    }

    /// The `has_key` a device's key bitmap answers with.
    fn has(keys: &[u32]) -> impl Fn(u32) -> Option<bool> + '_ {
        move |k| Some(keys.contains(&k))
    }

    #[test]
    fn the_typing_answer_has_three_states() {
        assert_eq!(typing_state(false, has(&[])), Some(false), "no keyboard capability: not a keyboard");
        assert_eq!(typing_state(true, has(&[KEY_A, KEY_Z, KEY_SPACE, KEY_ENTER])), Some(true));
        assert_eq!(typing_state(true, has(&[115, 116])), Some(false), "the side keys cannot type");
        // gpio-keys (volume up 115), pmic_pwrkey (power 116), pmic_resin
        // (volume down 114), the headset jack (play/pause 164): keyboards
        // to libinput, none can type (/proc/bus/input/devices on the
        // phone, 2026-11-09).
        assert_eq!(typing_state(true, has(&[113, 114, 115, 164, 226])), Some(false));
        // A number pad: digits and enter, no letters.
        assert_eq!(typing_state(true, has(&[KEY_ENTER, 71, 72, 73, 79, 80, 81, 82])), Some(false));
        assert_eq!(typing_state(true, |_| None), None, "unreadable keys: unknown, not absent");
        // A partial read stays unknown.
        assert_eq!(typing_state(true, |k| (k != KEY_ENTER).then_some(true)), None);
    }

    #[test]
    fn keyboards_count_whatever_the_wire() {
        // USB (a 2.4 GHz receiver is USB), Bluetooth: a typing keyboard
        // is the keyboard availability's Present.
        for (name, group, source) in [
            ("USB Keyboard", 11, Source::Usb),
            ("Receiver Keyboard", 12, Source::Usb),
            ("BT Keyboard", 13, Source::Bluetooth),
        ] {
            let mut reg = DeviceRegistry::default();
            let changed = reg.add_facts(keyboard("event20", name, group, source));
            assert_eq!(changed.class, Some(Class::Keyboard), "{name}");
            assert_eq!(reg.keyboard_availability(), Availability::Present, "{name}");
            assert_eq!(reg.pointer_availability(), Availability::Absent);
            let changed = reg.remove("event20");
            assert_eq!(reg.keyboard_availability(), Availability::Absent);
            assert!(changed.keyboard_changed);
        }
    }

    #[test]
    fn a_mouse_is_a_pointer_only() {
        let mut reg = DeviceRegistry::default();
        reg.add_facts(pointer("event20", "USB Mouse", 11, Source::Usb));
        assert_eq!(reg.pointer_availability(), Availability::Present);
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
        reg.remove("event20");
        assert_eq!(reg.pointer_availability(), Availability::Absent);
    }

    #[test]
    fn a_composites_control_collection_is_not_a_mouse() {
        let mut reg = DeviceRegistry::default();
        // The receiver's keyboard node and its consumer-control node are
        // one libinput device group.
        reg.add_facts(keyboard("event20", "Logitech K400", 7, Source::Usb));
        let changed = reg.add_facts(pointer("event21", "Logitech K400 Consumer Control", 7, Source::Usb));
        assert_eq!(changed.class, Some(Class::KeyboardAux));
        assert!(changed.pointer_added.is_empty());
        assert_eq!(reg.pointer_availability(), Availability::Absent);
        // And when the control node came first: it counts until its
        // keyboard sibling arrives and un-counts it.
        let mut reg = DeviceRegistry::default();
        let changed = reg.add_facts(pointer("event21", "Logitech K400 Consumer Control", 7, Source::Usb));
        assert_eq!(changed.class, Some(Class::Pointer));
        assert_eq!(changed.pointer_added.len(), 1);
        let changed = reg.add_facts(keyboard("event20", "Logitech K400", 7, Source::Usb));
        assert_eq!(
            changed.pointer_removed,
            vec![("event21".to_string(), "Logitech K400 Consumer Control".to_string())]
        );
        assert_eq!(reg.pointer_availability(), Availability::Absent);
    }

    #[test]
    fn a_composites_real_trackpad_is_a_pointer() {
        let mut reg = DeviceRegistry::default();
        // The touchpad node of a keyboard combo keeps the device's name
        // (no "Consumer Control"): it is a real pointer — and the
        // keyboard, the product's first interface, is no mouse sideband.
        reg.add_facts(Facts { iface: Some(0), ..keyboard("event20", "Combo Keyboard", 7, Source::Usb) });
        let changed =
            reg.add_facts(Facts { iface: Some(1), ..pointer("event21", "Combo Keyboard", 7, Source::Usb) });
        assert_eq!(changed.class, Some(Class::Pointer));
        assert_eq!(reg.pointer_availability(), Availability::Present);
        assert_eq!(reg.keyboard_availability(), Availability::Present);
    }

    #[test]
    fn a_typing_nodes_own_pointer_counts() {
        let mut reg = DeviceRegistry::default();
        // A keyboard with a trackpoint: one node, both capabilities.
        let changed = reg.add_facts(facts(
            "event20",
            "BT Keyboard Trackpoint",
            9,
            Source::Bluetooth,
            true,
            true,
            Some(true),
            false,
        ));
        assert_eq!(changed.class, Some(Class::Keyboard));
        assert_eq!(changed.pointer_added.len(), 1);
        assert_eq!(reg.keyboard_availability(), Availability::Present);
        assert_eq!(reg.pointer_availability(), Availability::Present);
    }

    /// The Razer DeathAdder Essential's nodes as the phone files them
    /// (2026-11-24): one device group, one vid:pid — the mouse's own
    /// pure-pointer node on interface 0 plus two keyboard collections
    /// on later interfaces (a "… Keyboard" macro one and a bare-named
    /// one), all typing-capable.
    fn razer(sysname: &str, name: &str, iface: u32, keyboard: bool, pointer: bool, typing: bool) -> Facts {
        Facts {
            vendor: 0x1532,
            product: 0x0098,
            iface: Some(iface),
            ..facts(sysname, name, 3, Source::Usb, keyboard, pointer, Some(typing), false)
        }
    }

    #[test]
    fn a_pointer_products_keyboard_sideband_does_not_count() {
        let mut reg = DeviceRegistry::default();
        reg.add_facts(razer("event5", "Razer Razer DeathAdder Essential", 0, false, true, false));
        let changed =
            reg.add_facts(razer("event6", "Razer Razer DeathAdder Essential Keyboard", 1, true, true, true));
        assert_eq!(changed.class, Some(Class::KeyboardAux));
        let changed =
            reg.add_facts(razer("event8", "Razer Razer DeathAdder Essential", 2, true, false, true));
        assert_eq!(changed.class, Some(Class::KeyboardAux));
        // Only the mouse plugged: no keyboard, the pointer counts.
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
        assert_eq!(reg.pointer_availability(), Availability::Present);
    }

    #[test]
    fn a_keyboard_demotes_when_its_products_pointer_arrives() {
        let mut reg = DeviceRegistry::default();
        // Enumeration reversed: the keyboard collections file first and
        // count, until the product's pure-pointer node shows them for
        // its sideband.
        reg.add_facts(razer("event6", "Razer Razer DeathAdder Essential Keyboard", 1, true, true, true));
        reg.add_facts(razer("event8", "Razer Razer DeathAdder Essential", 2, true, false, true));
        assert_eq!(reg.keyboard_availability(), Availability::Present);
        let changed =
            reg.add_facts(razer("event5", "Razer Razer DeathAdder Essential", 0, false, true, false));
        assert!(changed.keyboard_changed);
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
        assert_eq!(
            changed.reclassified,
            vec![("event6".to_string(), Class::KeyboardAux), ("event8".to_string(), Class::KeyboardAux)]
        );
    }

    #[test]
    fn a_sideband_counts_again_while_its_pointer_is_gone() {
        let mut reg = DeviceRegistry::default();
        reg.add_facts(razer("event5", "Razer Razer DeathAdder Essential", 0, false, true, false));
        reg.add_facts(razer("event6", "Razer Razer DeathAdder Essential Keyboard", 1, true, true, true));
        reg.add_facts(razer("event8", "Razer Razer DeathAdder Essential", 2, true, false, true));
        // The pointer node unregisters first (a partial teardown): the
        // keyboard nodes stand alone and count again until they go too.
        let changed = reg.remove("event5");
        assert_eq!(reg.keyboard_availability(), Availability::Present);
        assert_eq!(changed.reclassified.len(), 2);
        reg.remove("event6");
        reg.remove("event8");
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
    }

    #[test]
    fn a_shared_receivers_own_named_keyboard_counts() {
        let mut reg = DeviceRegistry::default();
        // A Unifying receiver's mouse and keyboard share the group but
        // the keyboard keeps its own product name and ids.
        reg.add_facts(Facts {
            vendor: 0x046d,
            product: 0xc52b,
            ..pointer("event20", "Logitech M185", 7, Source::Usb)
        });
        let changed = reg.add_facts(Facts {
            vendor: 0x046d,
            product: 0x4003,
            ..keyboard("event21", "Logitech K270", 7, Source::Usb)
        });
        assert_eq!(changed.class, Some(Class::Keyboard));
        assert_eq!(reg.keyboard_availability(), Availability::Present);
    }

    #[test]
    fn a_same_named_keyboard_of_another_product_counts() {
        let mut reg = DeviceRegistry::default();
        // The name and the interface order matched, the vendor/product
        // did not: not a sideband.
        reg.add_facts(Facts {
            vendor: 1,
            product: 1,
            iface: Some(0),
            ..pointer("event20", "Acme Mouse", 7, Source::Usb)
        });
        let changed = reg.add_facts(Facts {
            vendor: 2,
            product: 2,
            iface: Some(1),
            ..keyboard("event21", "Acme Mouse", 7, Source::Usb)
        });
        assert_eq!(changed.class, Some(Class::Keyboard));
    }

    #[test]
    fn a_name_prefix_without_the_space_is_no_sideband() {
        let mut reg = DeviceRegistry::default();
        // "Acme M185" starts with "Acme M18" but is its own product
        // name — only a verbatim name or a word boundary demotes.
        reg.add_facts(Facts {
            vendor: 1,
            product: 1,
            iface: Some(0),
            ..pointer("event20", "Acme M18", 7, Source::Usb)
        });
        let changed = reg.add_facts(Facts {
            vendor: 1,
            product: 1,
            iface: Some(1),
            ..keyboard("event21", "Acme M185", 7, Source::Usb)
        });
        assert_eq!(changed.class, Some(Class::Keyboard));
    }

    #[test]
    fn a_keyboard_on_an_earlier_interface_than_the_pointer_counts() {
        let mut reg = DeviceRegistry::default();
        // Same product, same name — but the keyboard is the product's
        // first interface (HID boot order): a real combo, not a
        // pointer product's sideband.
        reg.add_facts(Facts {
            vendor: 1,
            product: 1,
            iface: Some(1),
            ..pointer("event20", "Combo", 7, Source::Usb)
        });
        let changed = reg.add_facts(Facts {
            vendor: 1,
            product: 1,
            iface: Some(0),
            ..keyboard("event21", "Combo", 7, Source::Usb)
        });
        assert_eq!(changed.class, Some(Class::Keyboard));
        assert_eq!(reg.keyboard_availability(), Availability::Present);
    }

    #[test]
    fn the_phones_own_devices_never_count() {
        // A bustype-0 platform device is internal (the Duo 1's pm8941
        // keys, its headset jack: bus 0 on the phone, 2026-11-24).
        assert_eq!(Source::of(0), Source::Internal);
        assert_eq!(Source::of(0x19), Source::Internal);
        assert_eq!(Source::of(0x03), Source::Usb);
        let mut reg = DeviceRegistry::default();
        // gpio-keys and the PMIC's keys: keyboard-capable platform
        // devices that cannot type — internal.
        for (i, name) in ["gpio-keys", "pmic_pwrkey", "pmic_resin"].iter().enumerate() {
            let changed = reg.add_facts(facts(
                &format!("event{i}"),
                name,
                0,
                Source::Internal,
                true,
                false,
                Some(false),
                false,
            ));
            assert_eq!(changed.class, Some(Class::Internal), "{name}");
        }
        // The digitizer's pointer collection, excluded by name/ids.
        let changed = reg.add_facts(facts(
            "event9",
            "spi 045E:0C1D Stylus",
            4,
            Source::Usb,
            false,
            true,
            Some(false),
            true,
        ));
        assert_eq!(changed.class, Some(Class::Internal));
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
        assert_eq!(reg.pointer_availability(), Availability::Absent);
    }

    #[test]
    fn a_virtual_device_is_not_plugged() {
        let mut reg = DeviceRegistry::default();
        // A uinput keyboard that can type (Waydroid's, a test's): the
        // bus says software — it never counts.
        let changed = reg.add_facts(facts(
            "event30",
            "virtual keyboard",
            0,
            Source::Virtual,
            true,
            false,
            Some(true),
            false,
        ));
        assert_eq!(changed.class, Some(Class::Virtual));
        assert!(!changed.keyboard_changed);
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
    }

    #[test]
    fn a_touchscreen_node_counts_for_neither() {
        let mut reg = DeviceRegistry::default();
        let changed = reg.add_facts(facts(
            "event5",
            "Touchscreen Left",
            3,
            Source::Usb,
            false,
            false,
            Some(false),
            false,
        ));
        assert_eq!(changed.class, Some(Class::Other));
        assert!(changed.pointer_added.is_empty());
    }

    #[test]
    fn unreadable_keys_make_the_keyboard_unknown() {
        let mut reg = DeviceRegistry::default();
        let changed =
            reg.add_facts(facts("event20", "mystery keyboard", 0, Source::Usb, true, false, None, false));
        assert_eq!(changed.class, Some(Class::Unknown));
        assert!(changed.keyboard_changed);
        assert_eq!(reg.keyboard_availability(), Availability::Unknown);
        reg.remove("event20");
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
    }

    #[test]
    fn one_of_two_keyboards_leaving_keeps_it_present() {
        let mut reg = DeviceRegistry::default();
        reg.add_facts(keyboard("event20", "kbd one", 0, Source::Usb));
        reg.add_facts(keyboard("event21", "kbd two", 0, Source::Bluetooth));
        let changed = reg.remove("event20");
        assert_eq!(reg.keyboard_availability(), Availability::Present);
        assert!(!changed.keyboard_changed);
        let changed = reg.remove("event21");
        assert_eq!(reg.keyboard_availability(), Availability::Absent);
        assert!(changed.keyboard_changed);
    }

    /// The compositor's apply share of device-event → layout revision
    /// (P6): classify and file the node, read the availability, resolve
    /// the layout, take the roles — all before the DRM work, which is the
    /// device-measured rest. Not a gate (machines differ), a probe:
    /// `cargo test apply_path_latency -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn apply_path_latency() {
        use std::time::Instant;
        let mut reg = DeviceRegistry::default();
        let mut us = 0u128;
        for i in 0..10_000usize {
            let sysname = format!("event{}", i % 8);
            let t = Instant::now();
            reg.add_facts(keyboard(&sysname, "dock keyboard", 1 + i % 4, Source::Usb));
            let keyboard = reg.keyboard_availability();
            let layout = crate::laptop::resolve_layout(true, crate::laptop::LayoutPref::Auto, keyboard);
            std::hint::black_box(crate::laptop::panel_roles(true, layout, "DSI-1", "DSI-2"));
            us += t.elapsed().as_micros();
            let t = Instant::now();
            reg.remove(&sysname);
            let keyboard = reg.keyboard_availability();
            let layout = crate::laptop::resolve_layout(true, crate::laptop::LayoutPref::Auto, keyboard);
            std::hint::black_box(crate::laptop::panel_roles(true, layout, "DSI-1", "DSI-2"));
            us += t.elapsed().as_micros();
        }
        eprintln!(
            "20_000 device-add/remove + resolve + role cycles: {} µs ({} ns each)",
            us,
            us * 1000 / 20_000
        );
    }
}
