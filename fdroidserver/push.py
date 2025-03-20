#!/usr/bin/env python3
#
# vmpush.py - part of the FDroid server tools
# Copyright (C) 2024, Hans-Christoph Steiner <hans@eds.org>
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

"""Push files into the build setup for a given ApplicationID:versionCode.

Since this is an internal command, the strings are not localized.
"""

import os
import sys
import shutil
import logging
import tempfile
import traceback
import subprocess
from argparse import ArgumentParser
from pathlib import Path

from . import common, metadata


def podman_push(paths, appid, vercode, verbose=False):
    """Copy files into podmain container."""
    container_name = common.get_container_name(appid, vercode)
    for path in paths:
        common.podman_cp(
            container_name, path, f'{container_name}:{common.BUILD_HOME}/{path}'
        )
        common.podman_exec(
            appid,
            vercode,
            ['chown', '--recursive', 'vagrant:vagrant', f'{common.BUILD_HOME}/{path}'],
            verbose=verbose,
        )


def get_vagrant_bin_path():
    p = shutil.which("vagrant")
    if p is None:
        raise Exception(
            "'vagrant' not found, make sure it's installed and added to your path"
        )
    return p


def get_rsync_bin_path():
    p = shutil.which("rsync")
    if p is None:
        raise Exception(
            "'rsync' not found, make sure it's installed and added to your path"
        )
    return p


class TmpVgrntSshConf:
    """Context manager for getting access to a ssh config of a vagrant VM in form of a temp file."""

    def __init__(self, vagrant_bin_path, vagrant_vm_dir):
        self.vagrant_bin_path = vagrant_bin_path
        self.vagrant_vm_dir = vagrant_vm_dir

    def __enter__(self):
        self.ssh_config_tf = tempfile.NamedTemporaryFile('wt', encoding="utf8")
        self.ssh_config_tf.write(
            subprocess.check_output(
                [self.vagrant_bin_path, 'ssh-config'],
                cwd=self.vagrant_vm_dir,
            ).decode('utf8')
        )
        self.ssh_config_tf.flush()
        return self.ssh_config_tf.name

    def __exit__(self, exc_type, exc_value, traceback):
        self.ssh_config_tf.close()


def vagrant_push(paths, appid, vercode, verbose=False):
    """Push files into a build specific vagrant VM."""
    vgrntbin = get_vagrant_bin_path()
    rsyncbin = get_rsync_bin_path()

    vagrantfile = common.get_vagrantfile_path(appid, vercode)
    with TmpVgrntSshConf(vgrntbin, vagrantfile.parent) as ssh_config_file:
        for path in paths:
            cmd = [
                rsyncbin,
                '-av',
                '--relative',
                '-e',
                f'ssh -F {ssh_config_file}',
                path,
                'default:{}'.format(common.BUILD_HOME),
            ]
            subprocess.check_call(
                cmd,
            )
            subprocess.check_call(
                (
                    vgrntbin,
                    "ssh",
                    "-c",
                    f'chown --recursive vagrant:vagrant {common.BUILD_HOME}/{path}',
                ),
                cwd=vagrantfile.parent,
            )


def push_wrapper(
    paths,
    appid,
    vercode,
    virt_container_type,
    verbose=False,
):
    """Push files into VM/container."""
    if virt_container_type == 'vagrant':
        vagrant_push(paths, appid, vercode)
    elif virt_container_type == 'podman':
        podman_push(paths, appid, vercode, verbose=verbose)


def make_file_list(appid, vercode):
    """Assemble list of files/folders that go into this specific build."""
    files = [f'build/{appid}', f'metadata/{appid}.yml']
    app_dir = f'metadata/{appid}'
    if Path(app_dir).exists():
        files.append(app_dir)
    app, build = metadata.read_build_metadata(appid, vercode, check_disabled=False)

    for lib in build.srclibs:
        srclib = common.getsrclib(lib, 'build/srclib', basepath=True, prepare=False)
        if srclib:
            # srclib metadata file
            files.append(f"srclibs/{srclib[0]}.yml")
            # srclib sourcecode
            files.append(srclib[2])

    extlib_paths = [f"build/extlib/{lib}" for lib in build.extlibs]
    missing_extlibs = [p for p in extlib_paths if not os.path.exists(p)]
    if any(missing_extlibs):
        raise Exception(
            "error: requested missing extlibs: {}".format(" ".join(missing_extlibs))
        )
    files.extend(extlib_paths)

    return files


def create_build_dirs(appid, vercode, virt_container_type, verbose=False):
    """Create directories requied for running builds."""
    dirs = ('build', 'build/extlib', 'build/srclib', 'metadata', 'fdroidserver')
    for dir_name in dirs:
        dir_path = f'{common.BUILD_HOME}/{dir_name}'
        if virt_container_type == 'vagrant':
            common.vagrant_exec(
                appid,
                vercode,
                ['mkdir', '--parents', dir_path],
                verbose=verbose,
            )
        elif virt_container_type == 'podman':
            container_name = common.get_container_name(appid, vercode)
            common.podman_mkdir(container_name, dir_path)
            common.podman_exec(
                appid,
                vercode,
                ['chown', '--recursive', 'vagrant:vagrant', dir_path],
                verbose=verbose,
            )


def vmpush(appid, vercode, virt_container_type="vagrant", verbose=False):
    """Push all files into vm required for specified build."""
    create_build_dirs(appid, vercode, virt_container_type, verbose)

    push_wrapper(
        make_file_list(appid, vercode),
        appid,
        vercode,
        virt_container_type,
        verbose=verbose,
    )

    # fdroidserver is pushed in every build
    cwd = Path('.').absolute()
    try:
        os.chdir(Path(__file__).parent.parent.parent)
        push_wrapper(
            [
                'fdroidserver/fdroidserver',
                'fdroidserver/fdroid',
                'fdroidserver/gradlew-fdroid',
            ],
            appid,
            vercode,
            virt_container_type,
            verbose=verbose,
        )

        # fix owner after pushing files
        # TODO: check why sudo is working here, shouldn't that be locked already?
        common.inside_exec(
            appid,
            vercode,
            ['sudo', 'chown', '-R', 'vagrant:vagrant', '/home/vagrant'],
            virt_container_type=virt_container_type,
            verbose=verbose,
        )
    finally:
        os.chdir(cwd)


def main():
    """CLI main method for this subcommand."""
    parser = ArgumentParser(
        description="Push full build setup into the buildserver container/box."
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
        common.set_build_logging(appid, vercode)
        vmpush(
            appid,
            vercode,
            virt_container_type=common.get_virt_container_type_opt(options),
            verbose=options.verbose,
        )
    except Exception as e:
        if options.verbose:
            logging.error(traceback.format_exc())
        else:
            logging.error(e)
        sys.exit(1)


if __name__ == "__main__":
    main()
