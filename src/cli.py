"""
Command-line options for python -m src.main.

Without options the program starts the downloader as it always has.
"""
import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        allow_abbrev=False,
        description="Telegram Media Downloader. With no options it runs the downloader.",
    )
    command = parser.add_mutually_exclusive_group()
    command.add_argument(
        "--validate",
        action="store_true",
        help="check the config, the Telegram login, the sources and the storage "
        "paths, then exit. Downloads nothing and writes nothing.",
    )
    command.add_argument(
        "--preview",
        action="store_true",
        help="run one read-only dry-run check that reports each file it would "
        "download or skip. Downloads nothing and marks nothing.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the result of --validate or --preview as JSON",
    )
    parser.add_argument(
        "--report",
        metavar="PATH",
        help="with --preview, also write the JSON report to this file",
    )
    return parser


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.json and not (args.validate or args.preview):
        parser.error("--json needs --validate or --preview")
    if args.report is not None and not args.preview:
        parser.error("--report needs --preview")
    if args.report == "":
        parser.error("--report needs a file path")
    return args
