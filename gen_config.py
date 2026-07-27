#!/usr/bin/env python3
"""
gen_config.py — 从 control/*.json 生成构建配置头与资源清单

用法:
    python3 gen_config.py [--output path/app_config.h] [--input-dir control]

运行时机:
    - CMake 配置阶段自动调用
    - 或手动运行: python3 gen_config.py
"""

import json
import os
import sys
import argparse
import datetime


def load_json(path):
    """加载 JSON，移除顶层名为 "comment" 的键"""
    with open(path, "r", encoding="utf-8") as f:
        obj = json.load(f)
    obj.pop("comment", None)
    return obj


def validate_angle(val, name):
    if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 180:
        raise ValueError(f"{name} must be an integer in 0-180, got {val}")
    return val


def validate_rgb(val, name):
    if not isinstance(val, dict):
        raise ValueError(f"{name} must be an RGB object")
    for c in ["r", "g", "b"]:
        if (c not in val or isinstance(val[c], bool) or
                not isinstance(val[c], int) or val[c] < 0 or val[c] > 255):
            raise ValueError(f"{name}.{c} must be 0-255, got {val}")
    return val


def validate_positive_int(val, name):
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise ValueError(f"{name} must be a positive integer, got {val}")
    return val


def validate_int_range(val, name, min_value, max_value):
    if (isinstance(val, bool) or not isinstance(val, int) or
            val < min_value or val > max_value):
        raise ValueError(
            f"{name} must be an integer in {min_value}-{max_value}, got {val}"
        )
    return val


def validate_keyframes(keyframes):
    if not isinstance(keyframes, list) or not keyframes:
        raise ValueError("rgb.keyframes must contain at least one keyframe")

    prev_angle = None
    for idx, kf in enumerate(keyframes):
        angle = validate_angle(kf["angle"], f"rgb.keyframes[{idx}].angle")
        validate_rgb(kf, f"rgb.keyframes[{idx}]")
        if prev_angle is not None and angle <= prev_angle:
            raise ValueError(
                "rgb.keyframes must be strictly ascending by angle with no duplicates"
            )
        prev_angle = angle


def emit_display_defaults(out, display_type):
    out.append(f'#define CFG_DISPLAY_MODE_STRING "{display_type}"')
    out.append("#define CFG_MODE_IMAGES_DISPLAY_1 0")
    out.append("#define CFG_MODE_IMAGES_DISPLAY_2 0")
    out.append("#define CFG_MODE_CLOCK_DISPLAY    0")
    out.append("#define CFG_CLOCK_SHOW_DATE       1")
    out.append("#define CFG_CLOCK_SHOW_TIME       1")
    out.append("#define CFG_CLOCK_UPDATE_MS       1000")
    out.append("#define CFG_CLOCK_ANALOG_FACE_R   100")
    out.append("#define CFG_CLOCK_ANALOG_HOUR_LEN 60")
    out.append("#define CFG_CLOCK_ANALOG_MIN_LEN  80")
    out.append("#define CFG_CLOCK_ANALOG_SEC_LEN  90")
    out.append("#define CFG_CLOCK_ANALOG_SHOW_SEC 1")


def active_display_type(mode_select):
    if not mode_select:
        return "images_display_1"
    active = [m for m in mode_select if m.get("isCurrent", False)]
    if len(active) > 1:
        raise ValueError("modeSelect.json must contain at most one active display mode")
    return active[0].get("displayType", "images_display_1") if active else "images_display_1"


def generate_cmake_assets(base_dir, mode_select):
    display_type = active_display_type(mode_select)
    image_dir = os.path.join(base_dir, "control", "images", "c")
    by_mode = {
        "images_display_1": ["resized-image.c"],
        "images_display_2": ["emotion1.c", "emotion2.c", "emotion3.c", "emotion4.c"],
        "clockDisplay": [],
    }
    filenames = by_mode.get(display_type, [])
    lines = ["set(CONFIGURED_IMAGE_SOURCES"]
    lines.extend(f'    "{os.path.join(image_dir, name)}"' for name in filenames)
    lines.append(")")
    return "\n".join(lines) + "\n"


def generate_header(configs, mode_select):
    servo = configs["servo"]
    rgb = configs["rgb"]
    encoder = configs["encoder"]

    # === Validate ===
    servo_init = validate_angle(servo["initial_angle"], "servo.initial_angle")
    e2s = servo["ec11_to_servo"]
    e_min = validate_angle(e2s["ec11_min"], "servo.ec11_to_servo.ec11_min")
    e_max = validate_angle(e2s["ec11_max"], "servo.ec11_to_servo.ec11_max")
    s_min = validate_angle(e2s["servo_min"], "servo.ec11_to_servo.servo_min")
    s_max = validate_angle(e2s["servo_max"], "servo.ec11_to_servo.servo_max")
    if e_max <= e_min:
        raise ValueError("servo.ec11_to_servo.ec11_max must be greater than ec11_min")

    rgb_init = validate_rgb(rgb["initial"], "rgb.initial")
    keyframes = rgb["keyframes"]
    validate_keyframes(keyframes)

    enc_step = validate_positive_int(encoder["step_size"], "encoder.step_size")
    enc_init = validate_angle(encoder["initial_angle"], "encoder.initial_angle")
    enc_reset = validate_angle(encoder["reset_angle"], "encoder.reset_angle")

    # === Generate C header ===
    out = []
    out.append("// ===========================================")
    out.append("// app_config.h — 自动生成，请勿手动修改")
    out.append("// 由 gen_config.py 从 control/*.json 生成")
    out.append("// ===========================================")
    out.append("")
    out.append("#ifndef APP_CONFIG_H")
    out.append("#define APP_CONFIG_H")
    out.append("#include <stdint.h>")
    out.append("")
    out.append("/* ---- Encoder ---- */")
    out.append(f"#define CFG_ENCODER_STEP_SIZE   {enc_step}")
    out.append(f"#define CFG_ENCODER_INITIAL    {enc_init}")
    out.append(f"#define CFG_ENCODER_RESET      {enc_reset}")
    out.append("")

    out.append("/* ---- Servo ---- */")
    out.append(f"#define CFG_SERVO_INITIAL       {servo_init}")
    scale_num = s_max - s_min
    scale_den = e_max - e_min
    out.append(f"/* EC11->Servo: servo = servo_min + (ec11 - ec11_min) * (servo_max - servo_min) / (ec11_max - ec11_min) */")
    out.append(f"#define CFG_SERVO_SMIN          {s_min}")
    out.append(f"#define CFG_SERVO_SMAX          {s_max}")
    out.append(f"#define CFG_SERVO_EMIN          {e_min}")
    out.append(f"#define CFG_SERVO_EMAX          {e_max}")
    out.append(f"#define CFG_SERVO_SCALE_NUM     {scale_num}")
    out.append(f"#define CFG_SERVO_SCALE_DEN     {scale_den}")
    out.append(f"#define CFG_EC11_TO_SERVO(x) (((x) < CFG_SERVO_EMIN) ? CFG_SERVO_SMIN : (((x) > CFG_SERVO_EMAX) ? CFG_SERVO_SMAX : (CFG_SERVO_SMIN + ((x) - CFG_SERVO_EMIN) * CFG_SERVO_SCALE_NUM / CFG_SERVO_SCALE_DEN)))")
    out.append("")
    out.append("/* ---- RGB ---- */")
    out.append(f"#define CFG_RGB_INITIAL_R       {rgb_init['r']}")
    out.append(f"#define CFG_RGB_INITIAL_G       {rgb_init['g']}")
    out.append(f"#define CFG_RGB_INITIAL_B       {rgb_init['b']}")
    out.append(f"#define CFG_RGB_KEYFRAME_COUNT  {len(keyframes)}")
    out.append("")
    out.append("typedef struct {")
    out.append("    int angle;")
    out.append("    uint8_t r, g, b;")
    out.append("} rgb_keyframe_t;")
    out.append("")
    out.append("static const rgb_keyframe_t s_rgb_keyframes[CFG_RGB_KEYFRAME_COUNT] = {")
    for i, kf in enumerate(keyframes):
        comma = "," if i < len(keyframes) - 1 else ""
        out.append(f"    {{{kf['angle']}, {kf['r']}, {kf['g']}, {kf['b']}}}{comma}")
    out.append("};")

    # === Mode selection ===
    out.append("")
    out.append("/* ---- Display Mode ---- */")
    if mode_select:
        if not isinstance(mode_select, list):
            raise ValueError("modeSelect.json must contain a JSON array")
        active_modes = [m for m in mode_select if m.get("isCurrent", False)]
        if len(active_modes) > 1:
            raise ValueError("modeSelect.json must contain at most one active display mode")
        active = None
        for m in mode_select:
            if m.get("isCurrent", False):
                active = m
                break
        if active:
            dtype = active["displayType"]
            out.append(f'#define CFG_DISPLAY_MODE_STRING "{dtype}"')
            if dtype == "images_display_1":
                out.append("#define CFG_MODE_IMAGES_DISPLAY_1 1")
                out.append("#define CFG_MODE_IMAGES_DISPLAY_2 0")
                out.append("#define CFG_MODE_CLOCK_DISPLAY    0")
                out.append("#define CFG_CLOCK_SHOW_DATE       1")
                out.append("#define CFG_CLOCK_SHOW_TIME       1")
                out.append("#define CFG_CLOCK_UPDATE_MS       1000")
                out.append("#define CFG_CLOCK_ANALOG_FACE_R   100")
                out.append("#define CFG_CLOCK_ANALOG_HOUR_LEN 60")
                out.append("#define CFG_CLOCK_ANALOG_MIN_LEN  80")
                out.append("#define CFG_CLOCK_ANALOG_SEC_LEN  90")
                out.append("#define CFG_CLOCK_ANALOG_SHOW_SEC 1")
            elif dtype == "images_display_2":
                out.append("#define CFG_MODE_IMAGES_DISPLAY_1 0")
                out.append("#define CFG_MODE_IMAGES_DISPLAY_2 1")
                out.append("#define CFG_MODE_CLOCK_DISPLAY    0")
                out.append("#define CFG_CLOCK_SHOW_DATE       1")
                out.append("#define CFG_CLOCK_SHOW_TIME       1")
                out.append("#define CFG_CLOCK_UPDATE_MS       1000")
                out.append("#define CFG_CLOCK_ANALOG_FACE_R   100")
                out.append("#define CFG_CLOCK_ANALOG_HOUR_LEN 60")
                out.append("#define CFG_CLOCK_ANALOG_MIN_LEN  80")
                out.append("#define CFG_CLOCK_ANALOG_SEC_LEN  90")
                out.append("#define CFG_CLOCK_ANALOG_SHOW_SEC 1")
            elif dtype == "clockDisplay":
                out.append("#define CFG_MODE_IMAGES_DISPLAY_1 0")
                out.append("#define CFG_MODE_IMAGES_DISPLAY_2 0")
                out.append("#define CFG_MODE_CLOCK_DISPLAY    1")
                clock = active.get("clock", {})
                update_ms = validate_positive_int(
                    clock.get("updateIntervalMs", 1000),
                    "modeSelect.clock.updateIntervalMs"
                )
                out.append(f"#define CFG_CLOCK_SHOW_DATE       {1 if clock.get('showDate', True) else 0}")
                out.append(f"#define CFG_CLOCK_SHOW_TIME       {1 if clock.get('showTime', True) else 0}")
                out.append(f"#define CFG_CLOCK_UPDATE_MS       {update_ms}")
                analog = clock.get("analogStyle", {})
                face_radius = validate_int_range(
                    analog.get("faceRadius", 100),
                    "modeSelect.clock.analogStyle.faceRadius", 40, 120
                )
                hour_len = validate_int_range(
                    analog.get("hourHandLength", 60),
                    "modeSelect.clock.analogStyle.hourHandLength", 10, face_radius
                )
                minute_len = validate_int_range(
                    analog.get("minuteHandLength", 80),
                    "modeSelect.clock.analogStyle.minuteHandLength", 10, face_radius
                )
                second_len = validate_int_range(
                    analog.get("secondHandLength", 90),
                    "modeSelect.clock.analogStyle.secondHandLength", 10, face_radius
                )
                out.append(f"#define CFG_CLOCK_ANALOG_FACE_R   {face_radius}")
                out.append(f"#define CFG_CLOCK_ANALOG_HOUR_LEN {hour_len}")
                out.append(f"#define CFG_CLOCK_ANALOG_MIN_LEN  {minute_len}")
                out.append(f"#define CFG_CLOCK_ANALOG_SEC_LEN  {second_len}")
                out.append(f"#define CFG_CLOCK_ANALOG_SHOW_SEC {1 if analog.get('showSecondHand', True) else 0}")
            else:
                out.append("// Unknown display type, provide safe disabled-mode defaults")
                emit_display_defaults(out, dtype)
        else:
            out.append("// No active display mode found in modeSelect.json")
            out.append('#define CFG_DISPLAY_MODE_STRING "images_display_1"')
            out.append("#define CFG_MODE_IMAGES_DISPLAY_1 1")
            out.append("#define CFG_MODE_IMAGES_DISPLAY_2 0")
            out.append("#define CFG_MODE_CLOCK_DISPLAY    0")
            out.append("#define CFG_CLOCK_SHOW_DATE       1")
            out.append("#define CFG_CLOCK_SHOW_TIME       1")
            out.append("#define CFG_CLOCK_UPDATE_MS       1000")
            out.append("#define CFG_CLOCK_ANALOG_FACE_R   100")
            out.append("#define CFG_CLOCK_ANALOG_HOUR_LEN 60")
            out.append("#define CFG_CLOCK_ANALOG_MIN_LEN  80")
            out.append("#define CFG_CLOCK_ANALOG_SEC_LEN  90")
            out.append("#define CFG_CLOCK_ANALOG_SHOW_SEC 1")
    else:
        out.append("// modeSelect.json not found, default to images_display_1")
        out.append('#define CFG_DISPLAY_MODE_STRING "images_display_1"')
        out.append("#define CFG_MODE_IMAGES_DISPLAY_1 1")
        out.append("#define CFG_MODE_IMAGES_DISPLAY_2 0")
        out.append("#define CFG_MODE_CLOCK_DISPLAY    0")
        out.append("#define CFG_CLOCK_SHOW_DATE       1")
        out.append("#define CFG_CLOCK_SHOW_TIME       1")
        out.append("#define CFG_CLOCK_UPDATE_MS       1000")
        out.append("#define CFG_CLOCK_ANALOG_FACE_R   100")
        out.append("#define CFG_CLOCK_ANALOG_HOUR_LEN 60")
        out.append("#define CFG_CLOCK_ANALOG_MIN_LEN  80")
        out.append("#define CFG_CLOCK_ANALOG_SEC_LEN  90")
        out.append("#define CFG_CLOCK_ANALOG_SHOW_SEC 1")

    # === Build timestamp ===
    now = datetime.datetime.now()
    out.append("")
    out.append("/* ---- Build Timestamp (host PC time when flashed) ---- */")
    out.append(f"#define CFG_BUILD_YEAR  {now.year}")
    out.append(f"#define CFG_BUILD_MONTH {now.month}")
    out.append(f"#define CFG_BUILD_DAY   {now.day}")
    out.append(f"#define CFG_BUILD_HOUR  {now.hour}")
    out.append(f"#define CFG_BUILD_MIN   {now.minute}")

    out.append("")
    out.append("#endif /* APP_CONFIG_H */")

    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description="Generate app_config.h from control/*.json")
    parser.add_argument("--input-dir", default="control",
                        help="Directory containing JSON config files")
    parser.add_argument("--output", default="main/app_config.h",
                        help="Output header file path")
    parser.add_argument("--cmake-output",
                        help="Optional generated CMake file listing active image assets")
    args = parser.parse_args()

    base = os.path.dirname(os.path.abspath(__file__))
    input_dir = os.path.join(base, args.input_dir)
    output_path = os.path.join(base, args.output)
    cmake_output_path = os.path.join(base, args.cmake_output) if args.cmake_output else None

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    files = {
        "servo": os.path.join(input_dir, "servo.json"),
        "rgb": os.path.join(input_dir, "rgb.json"),
        "encoder": os.path.join(input_dir, "encoder.json"),
    }
    mode_select_path = os.path.join(input_dir, "modeSelect.json")

    configs = {}
    for name, path in files.items():
        if not os.path.exists(path):
            print(f"ERROR: Config file not found: {path}", file=sys.stderr)
            sys.exit(1)
        configs[name] = load_json(path)

    mode_select = None
    if os.path.exists(mode_select_path):
        with open(mode_select_path, "r", encoding="utf-8") as f:
            mode_select = json.load(f)

    try:
        header = generate_header(configs, mode_select)
    except Exception as e:
        print(f"ERROR: Config validation failed: {e}", file=sys.stderr)
        sys.exit(1)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(header)
    if cmake_output_path:
        os.makedirs(os.path.dirname(cmake_output_path), exist_ok=True)
        with open(cmake_output_path, "w", encoding="utf-8") as f:
            f.write(generate_cmake_assets(base, mode_select))

    now = datetime.datetime.now()
    print(f"Generated: {output_path}")
    print(f"  Servo initial: {configs['servo']['initial_angle']} deg")
    print(f"  Servo range: [{configs['servo']['ec11_to_servo']['servo_min']}, {configs['servo']['ec11_to_servo']['servo_max']}] from EC11 [{configs['servo']['ec11_to_servo']['ec11_min']}, {configs['servo']['ec11_to_servo']['ec11_max']}]")
    print(f"  RGB initial: ({configs['rgb']['initial']['r']}, {configs['rgb']['initial']['g']}, {configs['rgb']['initial']['b']})")
    print(f"  Encoder step: {configs['encoder']['step_size']} deg/tick")
    if mode_select:
        active = next((m for m in mode_select if m.get("isCurrent", False)), None)
        print(f"  Display mode: {active['displayType'] if active else 'none (default: images_display_1)'}")
    print(f"  Build time: {now.year}-{now.month:02d}-{now.day:02d} {now.hour:02d}:{now.minute:02d}")


if __name__ == "__main__":
    main()
