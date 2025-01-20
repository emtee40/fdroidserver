#!/usr/bin/env python3
#
# pull.py - part of the FDroid server tools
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

"""Pull a single file from the build setup for a given ApplicationID:versionCode.

Since this is an internal command, the strings are not localized.

"""

import os
import sys
import logging
import tarfile
import tempfile
import traceback
import subprocess
from argparse import ArgumentParser

from . import common, metadata, push


def podman_pull(appid, vercode, path):
    path_in_container = os.path.join(common.BUILD_HOME, path)
    container = common.get_podman_container(appid, vercode)
    stream, stat = container.get_archive(path_in_container)
    if not stat['linkTarget'].endswith(path) or stat['name'] != os.path.basename(path):
        logging.warning(f'{path} not found!')
        return
    with tempfile.NamedTemporaryFile(prefix=".fdroidserver_pull_", suffix=".tar") as tf:
        for i in stream:
            tf.write(i)
        tf.seek(0)
        with tarfile.TarFile(fileobj=tf, mode='r') as tar:
            tar.extract(stat['name'], 'unsigned', set_attrs=False)


def vagrant_pull(appid, vercode, path):
    vgrntfile = common.get_vagrantfile_path(appid, vercode)
    path_in_vm = os.path.join(common.BUILD_HOME, path)

    vgrntbin = push.get_vagrant_bin_path()
    rsyncbin = push.get_rsync_bin_path()

    with push.TmpVgrntSshConf(vgrntbin, vgrntfile.parent) as ssh_config_file:
        cmd = [
            rsyncbin,
            '-av',
            '-e',
            f'ssh -F {ssh_config_file}',
            f'default:{path_in_vm}',
            './unsigned',
        ]
        subprocess.check_call(cmd)

    # raise NotImplemented()


def make_file_list(appid, vercode):
    app, build = metadata.read_build_metadata(appid, vercode, check_disabled=False)
    ext = common.get_output_extension(build)
    return [
        os.path.join('unsigned', common.get_release_filename(app, build, ext)),
        os.path.join('unsigned', common.get_src_tarball_name(app.id, build.versionCode)),
    ]


def vmpull(appid, vercode, virt_container_type="vagrant", verbose=False):
    os.makedirs('unsigned', exist_ok=True)
    files = make_file_list(appid, vercode)
    for f in files:
        if verbose:
            logging.info(f"""Pulling {f} from {appid}:{vercode}""")
        if virt_container_type == 'vagrant':
            vagrant_pull(appid, vercode, f)
        elif virt_container_type == 'podman':
            podman_pull(appid, vercode, f)


def main():
    parser = ArgumentParser(
        description="Pull build products from the buildserver container/box."
    )
    common.setup_global_opts(parser)
    common.setup_virt_container_type_opts(parser)
    parser.add_argument(
        "APPID:VERCODE",
        help="Application ID with Version Code in the form APPID:VERCODE",
    )
    options = common.parse_args(parser)
    common.set_console_logging(options.verbose)

    try:
        appid, vercode = common.split_pkg_arg(options.__dict__['APPID:VERCODE'])
        vmpull(
            appid,
            vercode,
            virt_container_type=common.get_virt_container_type_opt(options),
            verbose=options.verbose,
        )
    except Exception as e:
        if options.verbose:
            traceback.print_exc()
        else:
            print(e)
        sys.exit(1)


if __name__ == "__main__":
    main()
