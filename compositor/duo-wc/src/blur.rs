//! Background blur for `ext-background-effect-v1` surfaces.
//!
//! The protocol object only carries the region. Rendering is deliberately
//! bounded: a blur element never exceeds [`MAX_WIDTH`]x[`MAX_HEIGHT`] physical
//! pixels, its capture is the padded bounding box of that region, and its
//! scanline mask is the client's rectilinear region. The Dock's helper uses
//! one-pixel rows so the curved capsule is not surrounded by a rectangular
//! halo. The texture is cached by Smithay's framebuffer-effect cache; no
//! output-sized texture is allocated.

use std::cell::RefCell;
use std::collections::hash_map::DefaultHasher;
use std::hash::{Hash, Hasher};

use smithay::backend::allocator::Fourcc;
use smithay::backend::renderer::element::{Element, Id, Kind, RenderElement};
use smithay::backend::renderer::gles::{
    GlesError, GlesFrame, GlesRenderer, GlesTexProgram, GlesTexture, Uniform, UniformName, UniformType,
};
use smithay::backend::renderer::utils::{CommitCounter, DamageSet, OpaqueRegions};
use smithay::backend::renderer::{Bind, BlitFrame, Frame, FrameContext, Offscreen, Texture, TextureFilter};
use smithay::reexports::wayland_server::protocol::wl_surface::WlSurface;
use smithay::utils::user_data::UserDataMap;
use smithay::utils::{Buffer as BufferCoords, Logical, Physical, Point, Rectangle, Scale, Size, Transform};
use smithay::wayland::background_effect::BackgroundEffectSurfaceCachedState;
use smithay::wayland::compositor::{self, RectangleKind};
use tracing::{info, warn};

/// Widest accepted blur element, physical pixels.
pub const MAX_WIDTH: i32 = 2048;
/// Highest accepted blur element, physical pixels.
pub const MAX_HEIGHT: i32 = 384;
/// Most pixels a blur capture may occupy.
pub const MAX_PIXELS: i64 = 768 * 1024;
/// Most rectangles accepted from one region.
pub const MAX_RECTS: usize = 512;
/// Logical blur radius before scaling. The kernel reaches twice `spread`;
/// `spread` is half this radius, so the padding matches the radius.
pub const RADIUS_LOGICAL: f64 = 6.0;

const SRC: &str = include_str!("blur_shader.glsl");

/// The compiled blur shader, once per renderer.
#[derive(Default)]
pub struct Gfx {
    program: Option<GlesTexProgram>,
    failed: bool,
    reported_active: bool,
}

impl Gfx {
    /// The blur texture shader, compiled on first use. `None` disables live
    /// blur and leaves the client's own translucent material as fallback.
    pub fn program(&mut self, renderer: &mut GlesRenderer) -> Option<GlesTexProgram> {
        if self.program.is_none() && !self.failed {
            match renderer.compile_custom_texture_shader(
                SRC,
                &[UniformName::new("texel", UniformType::_2f), UniformName::new("spread", UniformType::_1f)],
            ) {
                Ok(program) => {
                    info!("the background blur shader compiled");
                    self.program = Some(program);
                }
                Err(err) => {
                    warn!(?err, "the background blur shader did not compile");
                    self.failed = true;
                }
            }
        }
        self.program.clone()
    }
}

#[derive(Default)]
struct CaptureCache {
    texture: Option<GlesTexture>,
}

/// A physical rectangle after edge rounding.
fn phys_edges(rect: Rectangle<i32, Logical>, scale: Scale<f64>) -> Rectangle<i32, Physical> {
    let x0 = (rect.loc.x as f64 * scale.x).round() as i32;
    let y0 = (rect.loc.y as f64 * scale.y).round() as i32;
    let x1 = ((rect.loc.x + rect.size.w) as f64 * scale.x).round() as i32;
    let y1 = ((rect.loc.y + rect.size.h) as f64 * scale.y).round() as i32;
    Rectangle::new((x0, y0).into(), ((x1 - x0).max(0), (y1 - y0).max(0)).into())
}

/// A region's current additive rectangles, or `None` when it is absent,
/// empty, oversized, or uses subtraction (the shell never does; rendering a
/// subtraction as addition would be wrong).
fn blur_rects(surface: &WlSurface) -> Option<Vec<Rectangle<i32, Logical>>> {
    let region = compositor::with_states(surface, |states| {
        states.cached_state.get::<BackgroundEffectSurfaceCachedState>().current().blur_region.clone()
    })?;
    if region.rects.len() > MAX_RECTS
        || region.rects.iter().any(|(kind, _)| !matches!(*kind, RectangleKind::Add))
    {
        return None;
    }
    let rects: Vec<_> = region
        .rects
        .into_iter()
        .map(|(_, rect)| rect)
        .filter(|rect| rect.size.w > 0 && rect.size.h > 0)
        .collect();
    (!rects.is_empty()).then_some(rects)
}

/// Build the blur element for a layer surface whose surface-local logical
/// blur region is committed. `surface_loc` is the layer surface's logical
/// output-local location. Returns `None` for no region, an invalid region,
/// an overlarge region, or a shader failure; the client surface then simply
/// keeps its own material.
pub fn for_layer(
    renderer: &mut GlesRenderer,
    gfx: &mut Gfx,
    surface: &WlSurface,
    surface_loc: Point<i32, Logical>,
    scale: Scale<f64>,
    output_phys: Rectangle<i32, Physical>,
) -> Option<BlurElement> {
    let program = gfx.program(renderer)?;
    let logical_rects = blur_rects(surface)?;
    let mut physical = Vec::with_capacity(logical_rects.len());
    for rect in logical_rects {
        let mut rect = rect;
        rect.loc += surface_loc;
        let rect = phys_edges(rect, scale);
        if rect.size.w > 0 && rect.size.h > 0 {
            physical.push(rect);
        }
    }
    if physical.is_empty() {
        return None;
    }
    let mut bounds = physical[0];
    for rect in &physical[1..] {
        bounds = bounds.merge(*rect);
    }
    let radius = (RADIUS_LOGICAL * scale.x.max(scale.y)).ceil() as i32;
    let pad = radius + 2;
    let pad_point: Point<i32, Physical> = (pad, pad).into();
    let pad_size: Size<i32, Physical> = (2 * pad, 2 * pad).into();
    let padded = Rectangle::new(bounds.loc - pad_point, bounds.size + pad_size);
    let geometry = padded.intersection(output_phys)?;
    if geometry.size.w > MAX_WIDTH
        || geometry.size.h > MAX_HEIGHT
        || geometry.size.w as i64 * geometry.size.h as i64 > MAX_PIXELS
    {
        return None;
    }
    let mask: Vec<_> = physical
        .iter()
        .filter_map(|rect| {
            rect.intersection(geometry).map(|mut r| {
                r.loc -= geometry.loc;
                r
            })
        })
        .collect();
    if mask.is_empty() {
        return None;
    }

    fn hash_rect(hasher: &mut DefaultHasher, rect: Rectangle<i32, Physical>) {
        rect.loc.x.hash(hasher);
        rect.loc.y.hash(hasher);
        rect.size.w.hash(hasher);
        rect.size.h.hash(hasher);
    }

    // A stable id keyed by the wl_surface keeps Smithay's framebuffer-effect
    // cache alive across frames; the hash changes when geometry or the mask
    // does, so the element is damaged once even if its bounding box did not move.
    let mut hasher = DefaultHasher::new();
    hash_rect(&mut hasher, geometry);
    for rect in &mask {
        hash_rect(&mut hasher, *rect);
    }
    radius.hash(&mut hasher);
    let commit = CommitCounter::from((hasher.finish() % (usize::MAX as u64 - 1)) as usize + 1);
    if !gfx.reported_active {
        info!(?geometry, rectangles = mask.len(), "background blur is active");
        gfx.reported_active = true;
    }
    Some(BlurElement {
        id: Id::from_wayland_resource(surface).namespaced(0x626c7572),
        commit,
        geometry,
        mask,
        radius: radius as f32 / 2.0,
        program,
    })
}

/// One bounded framebuffer-capture blur element.
pub struct BlurElement {
    id: Id,
    commit: CommitCounter,
    geometry: Rectangle<i32, Physical>,
    /// Element-local physical rectangles clipping the blur to the client's region.
    mask: Vec<Rectangle<i32, Physical>>,
    /// Kernel step in texture pixels (half the blur radius).
    radius: f32,
    program: GlesTexProgram,
}

impl std::fmt::Debug for BlurElement {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("BlurElement").field("id", &self.id).field("geometry", &self.geometry).finish()
    }
}

impl Element for BlurElement {
    fn id(&self) -> &Id {
        &self.id
    }

    fn current_commit(&self) -> CommitCounter {
        self.commit
    }

    fn src(&self) -> Rectangle<f64, BufferCoords> {
        Rectangle::from_size(Size::from((self.geometry.size.w as f64, self.geometry.size.h as f64)))
    }

    fn geometry(&self, _scale: Scale<f64>) -> Rectangle<i32, Physical> {
        self.geometry
    }

    fn damage_since(&self, _scale: Scale<f64>, commit: Option<CommitCounter>) -> DamageSet<i32, Physical> {
        if self.commit.distance(commit).unwrap_or(1) == 0 {
            DamageSet::default()
        } else {
            DamageSet::from_slice(&[Rectangle::from_size(self.geometry.size)])
        }
    }

    fn opaque_regions(&self, _scale: Scale<f64>) -> OpaqueRegions<i32, Physical> {
        OpaqueRegions::default()
    }

    fn kind(&self) -> Kind {
        Kind::Unspecified
    }

    fn is_framebuffer_effect(&self) -> bool {
        true
    }
}

/// The raw framebuffer rectangle whose pixels are the logical output
/// rectangle `rect`, using the frame's own projection matrix. This avoids
/// hard-coding y orientation or rotation: the projection is the same one the
/// frame uses for every other element.
pub fn raw_copy_rect(
    projection: &[f32; 9],
    raw_size: Size<i32, Physical>,
    rect: Rectangle<i32, Physical>,
) -> Option<Rectangle<i32, Physical>> {
    // cgmath matrices are column-major in memory. For the affine transform:
    // ndc.x = a*x + b*y + tx, ndc.y = c*x + d*y + ty.
    let a = projection[0];
    let c = projection[1];
    let b = projection[3];
    let d = projection[4];
    let tx = projection[6];
    let ty = projection[7];
    let det = a * d - b * c;
    if det.abs() < 1e-8 {
        return None;
    }
    let corners = [
        (rect.loc.x as f32, rect.loc.y as f32),
        ((rect.loc.x + rect.size.w) as f32, rect.loc.y as f32),
        (rect.loc.x as f32, (rect.loc.y + rect.size.h) as f32),
        ((rect.loc.x + rect.size.w) as f32, (rect.loc.y + rect.size.h) as f32),
    ];
    let mut x0 = f32::MAX;
    let mut y0 = f32::MAX;
    let mut x1 = f32::MIN;
    let mut y1 = f32::MIN;
    for (x, y) in corners {
        // The projection takes the same logical output coordinates as the
        // element into NDC; NDC then maps onto the framebuffer's bottom-left
        // pixel coordinates.
        let ndc_x = a * x + b * y + tx;
        let ndc_y = c * x + d * y + ty;
        let rx = (ndc_x + 1.0) * 0.5 * raw_size.w as f32;
        let ry = (ndc_y + 1.0) * 0.5 * raw_size.h as f32;
        x0 = x0.min(rx);
        y0 = y0.min(ry);
        x1 = x1.max(rx);
        y1 = y1.max(ry);
    }
    // Matrix multiplication in f32 puts theoretically integral edges a few
    // ten-thousandths of a pixel outside the rectangle. Do not inflate the
    // capture for that round-off; real sub-pixel coverage still rounds outward.
    const EDGE_EPSILON: f32 = 0.001;
    let x0 = (x0 + EDGE_EPSILON).floor() as i32;
    let y0 = (y0 + EDGE_EPSILON).floor() as i32;
    let x1 = (x1 - EDGE_EPSILON).ceil() as i32;
    let y1 = (y1 - EDGE_EPSILON).ceil() as i32;
    Rectangle::new((x0, y0).into(), ((x1 - x0).max(0), (y1 - y0).max(0)).into())
        .intersection(Rectangle::from_size(raw_size))
}

impl RenderElement<GlesRenderer> for BlurElement {
    fn draw(
        &self,
        frame: &mut GlesFrame<'_, '_>,
        _src: Rectangle<f64, BufferCoords>,
        dst: Rectangle<i32, Physical>,
        damage: &[Rectangle<i32, Physical>],
        _opaque_regions: &[Rectangle<i32, Physical>],
        cache: Option<&UserDataMap>,
    ) -> Result<(), GlesError> {
        let Some(cache) = cache else {
            return Ok(());
        };
        let Some(data) = cache.get::<RefCell<CaptureCache>>() else {
            return Ok(());
        };
        let Some(texture) = data.borrow().texture.clone() else {
            return Ok(());
        };
        let mut masked = Vec::new();
        for damage in damage {
            for mask in &self.mask {
                if let Some(rect) = damage.intersection(*mask) {
                    masked.push(rect);
                }
            }
        }
        if masked.is_empty() {
            return Ok(());
        }
        let size = texture.size();
        frame.render_texture_from_to(
            &texture,
            Rectangle::from_size(size.to_f64()),
            dst,
            &masked,
            &[],
            frame.transformation(),
            1.0,
            Some(&self.program),
            &[
                Uniform::new("texel", (1.0 / size.w as f32, 1.0 / size.h as f32)),
                Uniform::new("spread", self.radius),
            ],
        )
    }

    fn capture_framebuffer(
        &self,
        frame: &mut GlesFrame<'_, '_>,
        _src: Rectangle<f64, BufferCoords>,
        dst: Rectangle<i32, Physical>,
        cache: &UserDataMap,
    ) -> Result<(), GlesError> {
        let transform = frame.transformation();
        let logical_size = frame.output_size();
        let mut raw_size = logical_size;
        if matches!(
            transform,
            Transform::_90 | Transform::_270 | Transform::Flipped90 | Transform::Flipped270
        ) {
            std::mem::swap(&mut raw_size.w, &mut raw_size.h);
        }
        let Some(raw_rect) = raw_copy_rect(frame.projection(), raw_size, dst) else {
            return Ok(());
        };
        if raw_rect.size.w <= 0 || raw_rect.size.h <= 0 {
            return Ok(());
        }
        let wanted: Size<i32, BufferCoords> = (raw_rect.size.w, raw_rect.size.h).into();
        let data = cache.get_or_insert(|| RefCell::new(CaptureCache::default()));
        let mut texture;
        let mut target;
        {
            let mut guard = FrameContext::renderer(frame);
            let renderer = guard.as_mut();
            {
                let mut data = data.borrow_mut();
                let make = match data.texture.as_ref() {
                    Some(texture) => texture.size() != wanted,
                    None => true,
                };
                if make {
                    data.texture = Some(renderer.create_buffer(Fourcc::Abgr8888, wanted)?);
                }
            }
            texture =
                data.borrow().texture.clone().ok_or(GlesError::UnsupportedPixelFormat(Fourcc::Abgr8888))?;
            target = renderer.bind(&mut texture)?;
        }
        frame.blit_to(&mut target, raw_rect, Rectangle::from_size(raw_rect.size), TextureFilter::Nearest)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn raw_rect_rejects_singular_projection() {
        assert_eq!(
            raw_copy_rect(&[0.0; 9], (100, 100).into(), Rectangle::new((0, 0).into(), (10, 10).into())),
            None
        );
    }

    #[test]
    fn raw_rect_matches_the_normal_projection() {
        // The GLES normal projection for a 1350x1800 framebuffer. Column-major:
        // ndc.x = 2x/1350 - 1, ndc.y = 2y/1800 - 1.
        let projection = [2.0 / 1350.0, 0.0, 0.0, 0.0, 2.0 / 1800.0, 0.0, -1.0, -1.0, 1.0];
        assert_eq!(
            raw_copy_rect(
                &projection,
                (1350, 1800).into(),
                Rectangle::new((100, 100).into(), (50, 30).into())
            ),
            Some(Rectangle::new((100, 100).into(), (50, 30).into()))
        );
    }

    #[test]
    fn raw_rect_matches_a_quarter_turn_projection() {
        // Output logical pixels 1800x1350 rendered through Transform::_90 onto
        // the phone's 1350x1800 framebuffer:
        // ndc.x = 1 - 2y/1350, ndc.y = 2x/1800 - 1.
        let projection = [0.0, 2.0 / 1800.0, 0.0, -2.0 / 1350.0, 0.0, 0.0, 1.0, -1.0, 1.0];
        let rect = raw_copy_rect(
            &projection,
            (1350, 1800).into(),
            Rectangle::new((100, 100).into(), (50, 30).into()),
        )
        .expect("a rotated rectangle");
        assert_eq!(rect.loc, (1220, 100).into());
        assert_eq!(rect.size, (30, 50).into());
    }
}
