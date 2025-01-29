#!/usr/bin/env python3
#
# build_local_prepare.py - part of the FDroid server tools
# Copyright (C) 2024, Michael Pöhn <michael@poehn.at>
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


import os
import logging
import pathlib

# import logging
import argparse

from fdroidserver import _
import fdroidserver.common


def log_tools_version(app, build, log_dir):
    log_path = os.path.join(
        log_dir, fdroidserver.common.get_toolsversion_logname(app, build)
    )
    with open(log_path, 'w') as f:
        f.write(fdroidserver.common.get_android_tools_version_log())


def install_ndk(build, config):
    """Make sure the requested NDK version is or gets installed.

    TODO: check if this should be moved to a script that runs before starting
    the build. e.g. `build_local_prepare` or `build_local_sudo`

    Parameters
    ----------
    build
        Metadata build entry that's about the build and may contain the
        requested NDK version
    config
        dictonariy holding config/default data from `./config.yml`
    """
    ndk_path = build.ndk_path()
    if build.ndk or (build.buildjni and build.buildjni != ['no']):
        if not ndk_path:
            logging.warning("Android NDK version '%s' could not be found!" % build.ndk)
            logging.warning("Configured versions:")
            for k, v in config['ndk_paths'].items():
                if k.endswith("_orig"):
                    continue
                logging.warning("  %s: %s" % (k, v))
            fdroidserver.common.auto_install_ndk(build)
        elif not os.path.isdir(ndk_path):
            logging.critical("Android NDK '%s' is not a directory!" % ndk_path)
            raise fdroidserver.exception.FDroidException()
    return ndk_path


def main():
    parser = argparse.ArgumentParser(
        description=_(
            "Download source code and initialize build environment "
            "for one specific build"
        ),
    )
    parser.add_argument(
        "APP:VERCODE",
        help=_("app id and version code tuple 'APPID:VERCODE'"),
    )

    # fdroid args/opts boilerplate
    fdroidserver.common.setup_global_opts(parser)
    options = fdroidserver.common.parse_args(parser)
    config = fdroidserver.common.get_config()

    config  # silence pyflakes

    package_name, version_code = fdroidserver.common.split_pkg_arg(
        options.__dict__['APP:VERCODE']
    )
    app, build = fdroidserver.metadata.read_build_metadata(package_name, version_code)

    # prepare folders for git/vcs checkout
    vcs, build_dir = fdroidserver.common.setup_vcs(app)
    srclib_dir = pathlib.Path('./build/srclib')
    extlib_dir = pathlib.Path('./build/extlib')
    log_dir = pathlib.Path('./logs')
    output_dir = pathlib.Path('./unsigned')
    for d in (srclib_dir, extlib_dir, log_dir, output_dir):
        d.mkdir(exist_ok=True, parents=True)

    # TODO: in the past this was only logged when running as 'fdroid build
    # --onserver', is this output still valuable or can we remove it?
    log_tools_version(app, build, log_dir)

    # do git/vcs checkout
    fdroidserver.common.prepare_source(
        vcs, app, build, build_dir, str(srclib_dir), str(extlib_dir)
    )

    # install ndk if required for this build
    install_ndk(build, config)

    # prepare for running cli commands
    # NOTE: unclear if this is required here
    # ndk_path = get_ndk_path(build)
    # fdroidserver.common.set_FDroidPopen_env(build)


if __name__ == "__main__":
    main()
