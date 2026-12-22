//! Renders the component gallery headlessly at 1440×900 and writes a PNG.
//! Usage: cargo run -p spiral-gpui --bin snapshot -- <output.png>

use std::error::Error;
use std::sync::Arc;

use gpui::{px, size, AppContext as _, HeadlessAppContext};
use gpui_platform::current_headless_renderer;
use spiral_gpui::gallery::Gallery;

fn main() -> Result<(), Box<dyn Error>> {
    let out = std::env::args().nth(1).unwrap_or_else(|| {
        std::env::temp_dir()
            .join("spiral-gallery.actual.png")
            .to_string_lossy()
            .into_owned()
    });
    if let Some(dir) = std::path::Path::new(&out).parent() {
        std::fs::create_dir_all(dir)?;
    }

    let mut cx = HeadlessAppContext::with_platform(
        gpui_platform::current_platform(true).text_system(),
        Arc::new(()),
        current_headless_renderer,
    );
    cx.update(spiral_gpui::fonts::load);
    let handle = cx.open_window(size(px(1440.0), px(900.0)), |_, cx| cx.new(|_| Gallery))?;
    cx.run_until_parked();
    let image = cx.capture_screenshot(handle.into())?;
    // The headless macOS renderer runs at the display scale (2x); the baseline
    // is defined at 1440x900 CSS pixels.
    let image = if (image.width(), image.height()) != (1440, 900) {
        image::imageops::resize(&image, 1440, 900, image::imageops::FilterType::Lanczos3)
    } else {
        image
    };
    image.save(&out)?;
    println!("wrote {out} ({}x{})", image.width(), image.height());
    Ok(())
}
