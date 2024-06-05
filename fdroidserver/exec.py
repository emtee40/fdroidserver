#!/usr/bin/env python3
#
# exec.py - part of the FDroid server tools
# Copyright (C) 2024, Hans-Christoph Steiner <hans@eds.org>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""Run an fdroidserver subcommand inside of the VM for the build.

Since this is an internal command, the strings are not localized.

"""

import sys
from argparse import ArgumentParser

from . import common


def main():
    parser = ArgumentParser(
        description="Run a subcommand in the buildserver container/box."
    )
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    parser.add_argument(
        "COMMAND", nargs="*", help="Command to run inside the container/box."
    )
    common.setup_global_opts(parser)
    options = common.parse_args(parser)
    common.set_console_logging(options.verbose)
    sys.exit(common.inside_exec(options.__dict__['APPID:VERCODE'], options.COMMAND))


if __name__ == "__main__":
    main()
