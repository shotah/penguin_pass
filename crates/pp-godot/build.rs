//! When the `steam` feature is on, set an rpath so `libsteam_api` beside `libpp_godot` loads
//! without `LD_LIBRARY_PATH` or `DYLD_LIBRARY_PATH`.

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    if std::env::var_os("CARGO_FEATURE_STEAM").is_some() {
        let target_os = std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
        match target_os.as_str() {
            "linux" => println!("cargo:rustc-cdylib-link-arg=-Wl,-rpath,$ORIGIN"),
            "macos" => println!("cargo:rustc-cdylib-link-arg=-Wl,-rpath,@loader_path"),
            _ => {}
        }
    }
}
