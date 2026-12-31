#!/usr/bin/env python3
"""Unpack a MindTheGapps ARM64 recovery ZIP into AOSP/LineageOS vendor/gapps/arm64/
with clean Soong Android.bp and arm64-vendor.mk for ANDROID_USE_GAPPS=true builds."""
import os
import shutil
import sys
import zipfile
from pathlib import Path

def main():
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <MindTheGapps.zip> <vendor/gapps/arm64>")
        sys.exit(1)

    zip_path = Path(sys.argv[1]).resolve()
    out_dir = Path(sys.argv[2]).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    prop_dir = out_dir / "proprietary"
    prop_dir.mkdir(parents=True, exist_ok=True)

    apks = []          # (module_name, rel_path, partition, privileged)
    overlays = []      # (module_name, rel_path, partition)
    jars = []          # (module_name, rel_path, partition)
    libs64 = []        # (module_name, rel_path, partition)
    copy_files = []    # (rel_path, target_dst)

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir() or not name.startswith("system/"):
                continue
            rel = name[len("system/"):]
            # Skip addon.d recovery scripts and tablet-only VelvetTitan (not tangorpro)
            if rel.startswith("addon.d/") or rel.startswith("product/priv-app/VelvetTitan/"):
                continue

            dst = prop_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(dst, "wb") as out:
                shutil.copyfileobj(src, out)

            parts = Path(rel).parts
            part = parts[0]  # product or system_ext
            sub = parts[1] if len(parts) > 1 else ""
            if part not in ("product", "system_ext"):
                continue

            if sub in ("app", "priv-app") and rel.endswith(".apk"):
                mod = Path(rel).stem
                apks.append((mod, f"proprietary/{rel}", part, sub == "priv-app"))
            elif sub == "overlay" and rel.endswith(".apk"):
                mod = Path(rel).stem
                overlays.append((mod, f"proprietary/{rel}", part))
            elif sub == "framework" and rel.endswith(".jar"):
                target_var = "$(TARGET_COPY_OUT_PRODUCT)" if part == "product" else "$(TARGET_COPY_OUT_SYSTEM_EXT)"
                sub_rel = "/".join(parts[1:])
                copy_files.append((f"proprietary/{rel}", f"{target_var}/{sub_rel}"))
            elif sub == "lib64" and rel.endswith(".so"):
                mod = Path(rel).stem
                libs64.append((mod, f"proprietary/{rel}", part))
            else:
                target_var = "$(TARGET_COPY_OUT_PRODUCT)" if part == "product" else "$(TARGET_COPY_OUT_SYSTEM_EXT)"
                sub_rel = "/".join(parts[1:])
                copy_files.append((f"proprietary/{rel}", f"{target_var}/{sub_rel}"))

    bp_lines = [
        "// Auto-generated from MindTheGapps ZIP by unpack-mindthegapps.py",
        "soong_namespace {",
        "}",
        "",
    ]
    pkg_names = []

    for mod, src, part, priv in sorted(apks):
        bp_name = f"Mtg{mod}" if mod in ("SetupWizard", "Wellbeing", "talkback") else mod
        # Keep APK stem name intact for Android PackageManager / privapp permissions
        pkg_names.append(bp_name)
        bp_lines.append("android_app_import {")
        bp_lines.append(f'    name: "{bp_name}",')
        bp_lines.append(f'    apk: "{src}",')
        bp_lines.append(f'    filename: "{Path(src).name}",')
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
        if mod == "SetupWizard":
            bp_lines.append('    overrides: ["Provision"],')
        bp_lines.append("}")
        bp_lines.append("")

    for mod, src, part in sorted(overlays):
        pkg_names.append(mod)
        bp_lines.append("prebuilt_overlay {")
        bp_lines.append(f'    name: "{mod}",')
        bp_lines.append(f'    src: "{src}",')
        bp_lines.append(f'    filename: "{Path(src).name}",')
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        bp_lines.append("}")
        bp_lines.append("")

    for mod, src, part in sorted(jars):
        pkg_names.append(mod)
        bp_lines.append("prebuilt_framework {")
        bp_lines.append(f'    name: "{mod}",')
        bp_lines.append(f'    src: "{src}",')
        bp_lines.append(f'    filename: "{Path(src).name}",')
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        bp_lines.append("}")
        bp_lines.append("")

    for mod, src, part in sorted(libs64):
        pkg_names.append(mod)
        bp_lines.append("cc_prebuilt_library_shared {")
        bp_lines.append(f'    name: "{mod}",')
        bp_lines.append("    target: {")
        bp_lines.append("        android_arm64: {")
        bp_lines.append(f'            srcs: ["{src}"],')
        bp_lines.append("        },")
        bp_lines.append("    },")
        bp_lines.append("    compile_multilib: \"64\",")
        bp_lines.append("    check_elf_files: false,")
        bp_lines.append("    strip: { none: true },")
        if part == "product":
            bp_lines.append("    product_specific: true,")
        elif part == "system_ext":
            bp_lines.append("    system_ext_specific: true,")
        bp_lines.append("}")
        bp_lines.append("")

    (out_dir / "Android.bp").write_text("\n".join(bp_lines), encoding="utf-8")

    mk_lines = [
        "# Auto-generated MindTheGapps 16.0 ARM64 product makefile",
        "PRODUCT_SOONG_NAMESPACES += vendor/gapps/arm64",
        "",
        "PRODUCT_PACKAGES += \\",
    ]
    for i, pkg in enumerate(pkg_names):
        suf = " \\" if i < len(pkg_names) - 1 else ""
        mk_lines.append(f"    {pkg}{suf}")
    mk_lines.append("")
    mk_lines.append("PRODUCT_COPY_FILES += \\")
    for i, (src, dst) in enumerate(sorted(copy_files)):
        suf = " \\" if i < len(copy_files) - 1 else ""
        mk_lines.append(f"    vendor/gapps/arm64/{src}:{dst}{suf}")
    mk_lines.append("")
    mk_lines.append("PRODUCT_SYSTEM_EXT_PROPERTIES += \\")
    mk_lines.append("    ro.setupwizard.mode=OPTIONAL \\")
    mk_lines.append("    ro.com.google.gmsversion=16_202604")
    mk_lines.append("")

    (out_dir / "arm64-vendor.mk").write_text("\n".join(mk_lines), encoding="utf-8")
    print(f"Generated {out_dir}/Android.bp and arm64-vendor.mk: "
          f"{len(apks)} APKs, {len(overlays)} overlays, {len(jars)} jars, "
          f"{len(libs64)} libs, {len(copy_files)} copy files.")

if __name__ == "__main__":
    main()
