#!/usr/bin/env python

"""Capture a Windows window and extract its text using Windows built-in OCR."""

import argparse
import os
import textwrap
import sys

import tpsup.ocrtools
import tpsup.uiatools

prog = os.path.basename(sys.argv[0]).replace("_cmd.py", "")

usage = textwrap.dedent(f"""
    {prog} switches

    -h        print help
""")

examples = textwrap.dedent(f"""
examples:

    # from cygwin, vi junk.txt, type some text, then print the OCR text
    {prog} --title-re "vi[m]? junk.txt"

    # continue above example
    {prog} --title-re "vi[m]? junk.txt" --wait-pattern "here i come"
    {prog} --title-re "vi[m]? junk.txt" --wait-pattern "here i come" --debug
    # type "here i come"

""")

parser = argparse.ArgumentParser(
    usage=usage,
    description="Capture a Windows window and extract its text using Windows built-in OCR.",
    formatter_class=argparse.RawDescriptionHelpFormatter,
    epilog=examples,
)

parser.add_argument("--title", dest="title", help="Exact title of the window to capture")
parser.add_argument("--title-re", "--title_re", dest="title_re", help="Regular expression to match the window title")
parser.add_argument("--process", "--process_id", dest="process", help="Process ID or name owning the window")
parser.add_argument("--pid", dest="pid", type=int, help="Process ID owning the window")
parser.add_argument("--class-name", "--class_name", dest="class_name", help="Window class name")
parser.add_argument("--control-type", "--control_type", dest="control_type", help="Window control type")
parser.add_argument("--handle", dest="handle", help="Window handle (HWND) to capture")
parser.add_argument("--lang", "--language", dest="lang", help=f"Windows OCR language (default: {tpsup.ocrtools.OCR_DEFAULTS['language']})", default=tpsup.ocrtools.OCR_DEFAULTS["language"])
parser.add_argument("--timeout", "--timeout_seconds", dest="timeout", help="Timeout in seconds (default: 10)", type=int, default=10)
parser.add_argument("--include-own-shell", "--include_own_shell", dest="include_own_shell", help="Include windows belonging to the shell that launched this script", action="store_true")
parser.add_argument("--match-index", "--match_index", dest="match_index", help="Index of the window to capture in case of multiple matches (default: 0)", type=int, default=0)
parser.add_argument("--debug-window-matches", "--debug_window_matches", dest="debug_window_matches", help="Print window match diagnostics", action="store_true")
parser.add_argument("--image-path", "--image_path", dest="image_path", help="Path to save the captured image for debugging")
parser.add_argument("--scale", "--scale_factor", dest="scale", help=f"Scaling factor (default: {tpsup.ocrtools.OCR_DEFAULTS['scale']})", type=float, default=tpsup.ocrtools.OCR_DEFAULTS["scale"])
parser.add_argument("--contrast", dest="contrast", help=f"Contrast adjustment (default: {tpsup.ocrtools.OCR_DEFAULTS['contrast']})", type=float, default=tpsup.ocrtools.OCR_DEFAULTS["contrast"])
parser.add_argument("--threshold", dest="threshold", help=f"Threshold 0-255 (default: {tpsup.ocrtools.OCR_DEFAULTS['threshold']})", type=int, default=tpsup.ocrtools.OCR_DEFAULTS["threshold"])
parser.add_argument("--wait-pattern", "--wait_pattern", dest="wait_pattern", help="Regex text to wait for in the OCR output")
parser.add_argument("--wait-timeout", "--wait_timeout", dest="wait_timeout", help="Maximum seconds to wait for --wait-pattern", type=float, default=tpsup.ocrtools.OCR_DEFAULTS["wait_timeout"])
parser.add_argument("--wait-interval", "--wait_interval", dest="wait_interval", help="Seconds between OCR polls", type=float, default=tpsup.ocrtools.OCR_DEFAULTS["wait_interval"])
parser.add_argument("--debug", "-d", dest="debug", help="Print OCR wait diagnostics", action="store_true")

args = parser.parse_args()

# if no arguments are provided, print help and exit
if len(sys.argv) == 1:
    parser.print_help()
    raise SystemExit(1)

try:
    app, window = tpsup.uiatools.find_window(
        title=args.title,
        title_re=args.title_re,
        process=args.process,
        pid=args.pid,
        class_name=args.class_name,
        control_type=args.control_type,
        handle=args.handle,
        backend="uia",
        timeout=args.timeout,
        include_own_shell=args.include_own_shell,
        match_index=args.match_index,
        debug_matches=args.debug_window_matches,
    )
except Exception as exc:
    print(f"Error finding window: {exc}", file=sys.stderr)
    raise SystemExit(1)

try:
    ocr_options = {
        "language": args.lang,
        "image_path": args.image_path,
        "scale": args.scale,
        "contrast": args.contrast,
        "threshold": args.threshold,
        "debug": 1 if args.debug else 0,
    }

    text = tpsup.ocrtools.ocr_window(
        window,
        wait_pattern=args.wait_pattern,
        wait_timeout=args.wait_timeout,
        wait_interval=args.wait_interval,
        **ocr_options,
    )
except TimeoutError as exc:
    print(f"Timed out waiting for pattern: {exc}", file=sys.stderr)
    if getattr(exc, "last_text", ""):
        print("--- Last OCR text ---", file=sys.stderr)
        print(exc.last_text, file=sys.stderr)
    raise SystemExit(1)
except Exception as exc:
    print(f"Error performing OCR: {exc}", file=sys.stderr)
    raise SystemExit(1)

print(text)
