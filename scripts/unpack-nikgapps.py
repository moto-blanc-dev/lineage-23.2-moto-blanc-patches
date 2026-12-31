#!/usr/bin/env python3
"""Unpack a NikGapps ARM64 recovery ZIP (e.g. Stock) into AOSP/LineageOS
vendor/gapps/arm64/ with clean Soong Android.bp and arm64-vendor.mk for
ANDROID_USE_GAPPS=true builds, including explicit AOSP/LineageOS overrides."""

import io
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

# Prefix-matched AOSP/LineageOS Soong modules replaced by each NikGapps Stock app
OVERRIDES_BY_PREFIX = {
    "LatinIMEGooglePrebuilt": ["LatinIME"],
    "CalculatorGooglePrebuilt": ["ExactCalculator"],
    "CalendarGooglePrebuilt": ["Etar", "Calendar"],
    "PrebuiltDeskClockGoogle": ["DeskClock"],
    "GoogleContacts": ["Contacts"],
    "GoogleDialer": ["Dialer"],
    "DocumentsUIGoogle": ["DocumentsUI"],
    "StorageManagerGoogle": ["StorageManager"],
    "PrebuiltBugle": ["messaging"],
    "Photos": ["Gallery2", "Glimpse"],
    "RecorderPrebuilt": ["Recorder"],
    "SoundPickerPrebuilt": ["SoundPicker"],
    "GoogleTTS": ["PicoTts"],
    "WallpaperPickerGoogleRelease": ["ThemePicker", "Backgrounds"],
    "PixelThemesStub": ["ThemesStub"],
    "NexusLauncherRelease": ["Launcher3QuickStep", "TrebuchetQuickStep"],
    "QuickAccessWallet": ["QuickAccessWallet"],
    "SettingsIntelligenceGooglePrebuilt": ["SettingsIntelligence"],
    "GoogleRestorePrebuilt": ["Seedvault"],
    "SetupWizardPrebuilt": ["Provision", "LineageSetupWizard"],
}

# Module names that would collide with upstream AOSP/LineageOS Soong module names
RENAME_COLLIDING_MODULES = {
    "QuickAccessWallet": "NikQuickAccessWallet",
    "SetupWizard": "NikSetupWizard",
    "Wellbeing": "NikWellbeing",
    "talkback": "NikTalkback",
}


def find_overrides(mod_stem: str) -> list[str]:
    for prefix, ov in OVERRIDES_BY_PREFIX.items():
        if (
            mod_stem == prefix
            or mod_stem.startswith(prefix + "_")
            or mod_stem.startswith(prefix + "-")
            or (prefix == "PixelThemesStub" and mod_stem.startswith(prefix))
        ):
            return ov
    return []


def sanitize_bp_name(raw_name: str) -> str:
    if raw_name in RENAME_COLLIDING_MODULES:
        return RENAME_COLLIDING_MODULES[raw_name]
    return re.sub(r"[^A-Za-z0-9_-]", "_", raw_name)


def decode_nik_path(entry_name: str, default_partition: str) -> tuple[str, str]:
    """Convert NikGapps '___dir___sub/file' path into (partition, rel_in_partition)."""
    loc = re.sub(r"^___", "", entry_name).replace("___", "/")
    parts = loc.split("/")
    first = parts[0]
    if first in ("system", "system_ext", "product", "vendor"):
        return first, "/".join(parts[1:])
    if first == "overlay":
        return "product", loc
    return default_partition, loc


def main():
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <NikGapps-*.zip> <vendor/gapps/arm64>")
        sys.exit(1)

    zip_path = Path(sys.argv[1]).resolve()
    out_dir = Path(sys.argv[2]).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    prop_dir = out_dir / "proprietary"
    prop_dir.mkdir(parents=True, exist_ok=True)

    apks = {}          # bp_name -> (orig_stem, src_rel, partition, privileged, apk_filename, overrides)
    overlays = {}      # bp_name -> (src_rel, partition, filename)
    libs64 = {}        # bp_name -> (src_rel, partition)
    system_etc = {}    # bp_name -> (src_rel, sub_dir, filename)
    copy_files = {}    # dst_target_path -> src_rel
    seen_frameworks = set()

    # Pre-extracted per-app JNI libs discovered alongside APKs (e.g. PrebuiltKeep)
    pending_app_libs = []  # (partition, app_sub, orig_dir, arch_rel, data)
    dir_to_bp_name = {}    # (partition, app_sub, orig_dir) -> bp_name

    with zipfile.ZipFile(zip_path, "r") as zf:
        appsets = sorted(n for n in zf.namelist() if n.startswith("AppSet/") and n.endswith(".zip"))
        if not appsets:
            print(f"ERROR: No AppSet/*.zip entries found in {zip_path}", file=sys.stderr)
            sys.exit(1)

        for ap in appsets:
            with zipfile.ZipFile(io.BytesIO(zf.read(ap)), "r") as sub:
                inst = sub.read("installer.sh").decode("utf-8", "replace") if "installer.sh" in sub.namelist() else ""
                m_part = re.search(r'default_partition="([^"]+)"', inst)
                default_part = m_part.group(1) if m_part else "product"

                for info in sub.infolist():
                    n = info.filename
                    if info.is_dir() or n in ("installer.sh", "uninstaller.sh", "customize.sh"):
                        continue

                    part, rel = decode_nik_path(n, default_part)
                    rel_parts = Path(rel).parts
                    if not rel_parts:
                        continue

                    # Special routing for ExtraFiles privapp-permissions split by partition
                    bn = Path(rel).name
                    if bn == "NikGapps-privapp-permissions-google.xml":
                        part = "system"
                        rel = "etc/permissions/" + bn
                        rel_parts = Path(rel).parts
                    elif bn == "NikGapps-privapp-permissions-google-p.xml":
                        part = "product"
                        rel = "etc/permissions/" + bn
                        rel_parts = Path(rel).parts
                    elif bn == "NikGapps-privapp-permissions-google-se.xml":
                        part = "system_ext"
                        rel = "etc/permissions/" + bn
                        rel_parts = Path(rel).parts

                    # Skip 32-bit libs on arm64-only builds & duplicate MarkupGoogle standalone .so
                    if rel_parts[0] == "lib":
                        continue
                    # Skip system/etc/textclassifier/*.model (LineageOS 23.2 ships newer QPR2 models)
                    if part == "system" and rel.startswith("etc/textclassifier/"):
                        continue

                    data = sub.read(info)

                    # Defer per-app extracted JNI libs (e.g. priv-app/PrebuiltKeep/lib/arm64/*.so)
                    if rel_parts[0] in ("app", "priv-app") and len(rel_parts) >= 5 and rel_parts[2] == "lib":
                        pending_app_libs.append((part, rel_parts[0], rel_parts[1], "/".join(rel_parts[2:]), data))
                        continue

                    if part not in ("system", "product", "system_ext"):
                        continue

                    src_rel = f"proprietary/{part}/{rel}"
                    dst_fs = prop_dir / part / rel
                    dst_fs.parent.mkdir(parents=True, exist_ok=True)
                    dst_fs.write_bytes(data)

                    top = rel_parts[0]
                    if top in ("app", "priv-app") and rel.endswith(".apk"):
                        stem = Path(rel).stem
                        orig_dir = rel_parts[1]
                        bp_name = sanitize_bp_name(stem)
                        dir_to_bp_name[(part, top, orig_dir)] = bp_name
                        apks[bp_name] = (
                            stem,
                            src_rel,
                            part,
                            top == "priv-app",
                            Path(rel).name,
                            find_overrides(stem),
                        )
                    elif top == "overlay" and rel.endswith(".apk"):
                        stem = Path(rel).stem
                        bp_name = sanitize_bp_name(stem)
                        overlays[bp_name] = (src_rel, part, Path(rel).name)
                    elif top == "lib64" and rel.endswith(".so"):
                        stem = Path(rel).stem
                        libs64[stem] = (src_rel, part)
                    elif part == "system" and top == "etc":
                        sub_dir = "/".join(rel_parts[1:-1])
                        system_etc[bn] = (src_rel, sub_dir, bn)
                    else:
                        if part == "product" and top == "framework" and rel.endswith(".jar"):
                            seen_frameworks.add(bn)
                        target_var = {
                            "product": "$(TARGET_COPY_OUT_PRODUCT)",
                            "system_ext": "$(TARGET_COPY_OUT_SYSTEM_EXT)",
                            "system": "$(TARGET_COPY_OUT_SYSTEM)",
                        }[part]
                        copy_files[f"{target_var}/{rel}"] = src_rel

    # Place per-app extracted JNI libs as cc_prebuilt_library_shared + install_symlink
    # (Soong forbids ELF files in PRODUCT_COPY_FILES)
    app_lib_symlinks = {}  # sym_name -> (part, installed_location, lib_stem)
    for part, app_sub, orig_dir, lib_rel, data in pending_app_libs:
        bp_name = dir_to_bp_name.get((part, app_sub, orig_dir), sanitize_bp_name(orig_dir))
        so_name = Path(lib_rel).name
        lib_stem = Path(lib_rel).stem
        lib_src_rel = f"proprietary/{part}/lib64/{so_name}"
        dst_fs = prop_dir / part / "lib64" / so_name
        dst_fs.parent.mkdir(parents=True, exist_ok=True)
        dst_fs.write_bytes(data)
        libs64[lib_stem] = (lib_src_rel, part)
        sym_name = sanitize_bp_name(f"{bp_name}_{lib_stem}_symlink")
        app_lib_symlinks[sym_name] = (part, f"{app_sub}/{bp_name}/{lib_rel}", lib_stem)

    # Generate required shared library XML descriptors for jars present in product/framework
    gen_perms = {}
    if "com.google.android.dialer.support.jar" in seen_frameworks:
        gen_perms["com.google.android.dialer.support.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<permissions>
    <library name="com.google.android.dialer.support"
        file="/product/framework/com.google.android.dialer.support.jar" />
    <feature name="com.google.android.apps.dialer.SUPPORTED" />
    <feature name="com.google.android.apps.dialer.call_recording_audio" />
</permissions>
"""
    if "com.google.android.maps.jar" in seen_frameworks:
        gen_perms["com.google.android.maps.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<permissions>
    <library name="com.google.android.maps"
        file="/product/framework/com.google.android.maps.jar" />
</permissions>
"""
    for fn, xml_body in gen_perms.items():
        rel = f"etc/permissions/{fn}"
        src_rel = f"proprietary/product/{rel}"
        dst_fs = prop_dir / "product" / rel
        dst_fs.parent.mkdir(parents=True, exist_ok=True)
        dst_fs.write_text(xml_body, encoding="utf-8")
        copy_files[f"$(TARGET_COPY_OUT_PRODUCT)/{rel}"] = src_rel

    # Emit Android.bp
    bp_lines = [
        f"// Auto-generated from {zip_path.name} by unpack-nikgapps.py",
        "soong_namespace {",
        "}",
        "",
    ]
    pkg_names = []

    for bp_name in sorted(apks):
        _stem, src_rel, part, priv, apk_fn, ov = apks[bp_name]
        pkg_names.append(bp_name)
        bp_lines.append("android_app_import {")
        bp_lines.append(f'    name: "{bp_name}",')
        bp_lines.append(f'    apk: "{src_rel}",')
        bp_lines.append(f'    filename: "{apk_fn}",')
        bp_lines.append("    preprocessed: true,")
        bp_lines.append("    dex_preopt: {")
        bp_lines.append("        enabled: false,")
        bp_lines.append("    },")
        if priv:
            bp_lines.append("    privileged: true,")
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        if ov:
            ov_str = ", ".join(f'"{x}"' for x in ov)
            bp_lines.append(f"    overrides: [{ov_str}],")
        bp_lines.append("}")
        bp_lines.append("")

    for bp_name in sorted(overlays):
        src_rel, part, fn = overlays[bp_name]
        pkg_names.append(bp_name)
        bp_lines.append("prebuilt_overlay {")
        bp_lines.append(f'    name: "{bp_name}",')
        bp_lines.append(f'    src: "{src_rel}",')
        bp_lines.append(f'    filename: "{fn}",')
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        bp_lines.append("}")
        bp_lines.append("")

    for bp_name in sorted(libs64):
        src_rel, part = libs64[bp_name]
        pkg_names.append(bp_name)
        bp_lines.append("cc_prebuilt_library_shared {")
        bp_lines.append(f'    name: "{bp_name}",')
        bp_lines.append("    target: {")
        bp_lines.append("        android_arm64: {")
        bp_lines.append(f'            srcs: ["{src_rel}"],')
        bp_lines.append("        },")
        bp_lines.append("    },")
        bp_lines.append('    compile_multilib: "64",')
        bp_lines.append("    check_elf_files: false,")
        bp_lines.append("    strip: { none: true },")
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        bp_lines.append("}")
        bp_lines.append("")

    for sym_name in sorted(app_lib_symlinks):
        part, installed_loc, lib_stem = app_lib_symlinks[sym_name]
        pkg_names.append(sym_name)
        bp_lines.append("install_symlink {")
        bp_lines.append(f'    name: "{sym_name}",')
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        bp_lines.append(f'    installed_location: "{installed_loc}",')
        bp_lines.append(f'    symlink_target: "/{part}/lib64/{lib_stem}.so",')
        bp_lines.append(f'    required: ["{lib_stem}"],')
        bp_lines.append("}")
        bp_lines.append("")

    for bp_name in sorted(system_etc):
        src_rel, sub_dir, fn = system_etc[bp_name]
        pkg_names.append(bp_name)
        bp_lines.append("prebuilt_etc {")
        bp_lines.append(f'    name: "{bp_name}",')
        bp_lines.append(f'    src: "{src_rel}",')
        bp_lines.append(f'    filename: "{fn}",')
        if sub_dir:
            bp_lines.append(f'    sub_dir: "{sub_dir}",')
        bp_lines.append("}")
        bp_lines.append("")

    (out_dir / "Android.bp").write_text("\n".join(bp_lines), encoding="utf-8")

    # Emit arm64-vendor.mk
    mk_lines = [
        f"# Auto-generated from {zip_path.name} by unpack-nikgapps.py",
        "PRODUCT_SOONG_NAMESPACES += vendor/gapps/arm64",
        "",
        "PRODUCT_PACKAGES += \\",
    ]
    for i, pkg in enumerate(pkg_names):
        suf = " \\" if i < len(pkg_names) - 1 else ""
        mk_lines.append(f"    {pkg}{suf}")
    mk_lines.append("")
    mk_lines.append("PRODUCT_COPY_FILES += \\")
    sorted_copies = sorted(copy_files.items())
    for i, (dst, src) in enumerate(sorted_copies):
        suf = " \\" if i < len(sorted_copies) - 1 else ""
        mk_lines.append(f"    vendor/gapps/arm64/{src}:{dst}{suf}")
    mk_lines.append("")
    mk_lines.append("PRODUCT_PRODUCT_PROPERTIES += \\")
    prod_props = [
        "ro.com.google.ime.theme_id=5",
        "ro.com.google.ime.kb_pad_port_b=8",
        "ro.com.google.ime.height_ratio=1.025",
        "ro.com.google.ime.system_lm_dir=/product/usr/share/ime/google/d3_lms",
        "ro.opa.eligible_device=true",
        "setupwizard.feature.baseline_setupwizard_enabled=true",
        "ro.setupwizard.enterprise_mode=1",
        "ro.setupwizard.rotation_locked=true",
        "setupwizard.enable_assist_gesture_training=true",
        "setupwizard.feature.skip_button_use_mobile_data.carrier1839=true",
        "setupwizard.feature.show_pai_screen_in_main_flow.carrier1839=false",
        "setupwizard.feature.show_pixel_tos=false",
        "setupwizard.feature.show_digital_warranty=true",
        "ro.setupwizard.esim_cid_ignore=00000001",
        "setupwizard.feature.enable_wifi_tracker=true",
        "setupwizard.feature.portal_notification=true",
        "setupwizard.feature.lifecycle_refactoring=true",
        "setupwizard.feature.notification_refactoring=true",
    ]
    for i, prop in enumerate(prod_props):
        suf = " \\" if i < len(prod_props) - 1 else ""
        mk_lines.append(f"    {prop}{suf}")
    mk_lines.append("")
    mk_lines.append("PRODUCT_SYSTEM_EXT_PROPERTIES += \\")
    mk_lines.append("    ro.setupwizard.mode=OPTIONAL \\")
    mk_lines.append("    ro.com.google.gmsversion=16_202602")
    mk_lines.append("")

    (out_dir / "arm64-vendor.mk").write_text("\n".join(mk_lines), encoding="utf-8")
    print(
        f"Generated {out_dir}/Android.bp and arm64-vendor.mk from {zip_path.name}: "
        f"{len(apks)} APKs, {len(overlays)} overlays, {len(libs64)} libs64, "
        f"{len(system_etc)} system/etc modules, {len(copy_files)} copy files."
    )


if __name__ == "__main__":
    main()
