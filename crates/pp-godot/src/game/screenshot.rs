use super::imports::*;

#[derive(Clone, Copy)]
pub(crate) enum ScreenshotLayout {
    Rgb8,
    Rgba8,
    Bgr8,
    Bgra8,
}

impl ScreenshotLayout {
    pub(crate) fn bytes_per_pixel(self) -> usize {
        match self {
            Self::Rgb8 | Self::Bgr8 => 3,
            Self::Rgba8 | Self::Bgra8 => 4,
        }
    }
}

pub(crate) struct PendingScreenshot {
    pub(crate) path: PathBuf,
    pub(crate) width: u32,
    pub(crate) height: u32,
    pub(crate) layout: ScreenshotLayout,
}

impl PendingScreenshot {
    pub(crate) fn expected_bytes(&self) -> usize {
        self.width as usize * self.height as usize * self.layout.bytes_per_pixel()
    }
}

pub(crate) fn spawn_png_write(
    path: PathBuf,
    width: u32,
    height: u32,
    layout: ScreenshotLayout,
    raw: Vec<u8>,
) {
    let payload = Arc::new(std::sync::Mutex::new(Some((
        path, width, height, layout, raw,
    ))));
    let work_payload = Arc::clone(&payload);
    let work = move || {
        if let Some((path, width, height, layout, raw)) = work_payload.lock().unwrap().take() {
            write_screenshot_png(path, width, height, layout, raw);
        }
    };
    if std::thread::Builder::new()
        .name("pp-screenshot".to_owned())
        .spawn(work)
        .is_err()
        && let Some((path, width, height, layout, raw)) = payload.lock().unwrap().take()
    {
        let _ = std::thread::spawn(move || write_screenshot_png(path, width, height, layout, raw));
    }
}

fn write_screenshot_png(
    path: PathBuf,
    width: u32,
    height: u32,
    layout: ScreenshotLayout,
    raw: Vec<u8>,
) {
    let pixels = width as usize * height as usize;
    let expected = pixels.saturating_mul(layout.bytes_per_pixel());
    if raw.len() < expected || pixels == 0 {
        return;
    }
    let mut rgb = Vec::with_capacity(pixels.saturating_mul(3));
    match layout {
        ScreenshotLayout::Rgb8 => rgb.extend_from_slice(&raw[..expected]),
        ScreenshotLayout::Rgba8 => {
            for chunk in raw[..expected].as_chunks::<4>().0 {
                rgb.extend_from_slice(&chunk[0..3]);
            }
        }
        ScreenshotLayout::Bgr8 => {
            for chunk in raw[..expected].as_chunks::<3>().0 {
                rgb.extend_from_slice(&[chunk[2], chunk[1], chunk[0]]);
            }
        }
        ScreenshotLayout::Bgra8 => {
            for chunk in raw[..expected].as_chunks::<4>().0 {
                rgb.extend_from_slice(&[chunk[2], chunk[1], chunk[0]]);
            }
        }
    }
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let Ok(file) = std::fs::File::create(&path) else {
        return;
    };
    let writer = BufWriter::new(file);
    let mut encoder = png::Encoder::new(writer, width, height);
    encoder.set_color(png::ColorType::Rgb);
    encoder.set_depth(png::BitDepth::Eight);
    encoder.set_compression(png::Compression::Fast);
    let Ok(mut writer) = encoder.write_header() else {
        return;
    };
    let _ = writer.write_image_data(&rgb);
}
