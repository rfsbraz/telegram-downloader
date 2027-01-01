"""
Command-line options for python -m src.main.

Without options the program starts the downloader as it always has.
"""
import argparse


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        allow_abbrev=False,
        description="Telegram Media Downloader. With no options it runs the downloader.",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="check the config, the Telegram login, the sources and the storage "
        "paths, then exit. Downloads nothing and writes nothing.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the result of --validate as JSON",
    )
    args = parser.parse_args(argv)
    if args.json and not args.validate:
        parser.error("--json needs --validate")
    return args
