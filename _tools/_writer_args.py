"""Strict arguments for writers. CLI callers disable bytecode writes before importing this."""
import argparse
from pathlib import Path
import sys


class WriterParser(argparse.ArgumentParser):
    def __init__(self, *, full_help=False, **kwargs):
        super().__init__(add_help=False, allow_abbrev=False, **kwargs)
        self.full_help = full_help
        self.add_argument("-h", "--help", action="store_true", dest="_show_help",
                          help="show this help message and exit")

    def print_usage(self, file=None):
        print(" ".join(self.format_usage().split()), file=file)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2)

    def parse_args(self, args=None, namespace=None):
        parsed = super().parse_args(args, namespace)
        if parsed._show_help:
            if self.full_help:
                self.print_help()
            else:
                self.print_usage()
            self.exit()
        return parsed


def flags(*options, argv=None):
    parser = WriterParser()
    for option in options:
        parser.add_argument(option, action="store_true")
    return parser.parse_args(argv)


def root_and_apply():
    parser = WriterParser(usage="%(prog)s [-h] [ROOT] [--apply]")
    parser.add_argument("root", nargs="?", metavar="ROOT")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if sys.argv[1:2] == ["--apply"]:
        if args.root is not None:
            parser.error("ROOT must come first")
        # These tools have always used the first argument as the root.
        return Path("--apply"), True
    return Path(args.root or "."), args.apply
