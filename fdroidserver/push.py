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
import tarfile
import tempfile
import traceback
import subprocess
from argparse import ArgumentParser
from pathlib import Path

from . import common, metadata
from .exception import BuildException


def podman_push(paths, appid, vercode, recursive, root):
    """Push relative paths into the podman container using the tar method.

    This builds up a tar file from the supplied paths to send into
    container via put_archive(). This assumes it is running in the
    base of fdroiddata and it will push into common.BUILD_HOME in the
    container.

    This is a version of podman.api.create_tar() that builds up via
    adding paths rather than giving a base dir and an exclude list.

    """

    def _tar_perms_filter(tarinfo):
        """Force perms to something safe."""
        if '__pycache__' in tarinfo.name:
            return

        if root:
            tarinfo.uid = tarinfo.gid = 0
            tarinfo.uname = tarinfo.gname = 'root'
        else:
            tarinfo.uid = tarinfo.gid = 1000
            tarinfo.uname = tarinfo.gname = 'vagrant'

        if tarinfo.isdir():
            tarinfo.mode = 0o0755
        elif tarinfo.isfile():
            if tarinfo.mode & 0o111:
                tarinfo.mode = 0o0755
            else:
                tarinfo.mode = 0o0644
        elif not tarinfo.issym():  # symlinks shouldn't need perms set
            raise BuildException(f'{tarinfo.name} is not a file or directory!')
        return tarinfo

    if isinstance(paths, Path):
        paths = [str(paths)]
    if isinstance(paths, str):
        paths = [paths]

    container = common.get_podman_container(appid, vercode)
    with tempfile.TemporaryFile() as tf:
        with tarfile.TarFile(fileobj=tf, mode='w') as tar:
            for f in paths:
                if Path(f).is_absolute():
                    raise BuildException(f'{f} must be relative to {Path.cwd()}')
                # throw ValueError on bad path
                f = (Path.cwd() / f).resolve().relative_to(Path.cwd())
                tar.add(f, recursive=recursive, filter=_tar_perms_filter)
        tf.seek(0)
        container.put_archive(common.BUILD_HOME, tf.read())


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


def vagrant_push(paths, appid, vercode, recursive, root, verbose=False):
    """Push files into a build specific vagrant VM."""
    vgrntbin = get_vagrant_bin_path()
    rsyncbin = get_rsync_bin_path()

    vagrantfile = common.get_vagrantfile_path(appid, vercode)
    with TmpVgrntSshConf(vgrntbin, vagrantfile.parent) as ssh_config_file:
        vm_user = "root" if root else "vagrant"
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
                    f'chown --recursive {vm_user}:{vm_user} {common.BUILD_HOME}/{path}',
                ),
                cwd=vagrantfile.parent,
            )


def push_wrapper(
    paths,
    appid,
    vercode,
    virt_container_type,
    recursive=True,
    root=False,
    verbose=False,
):
    if virt_container_type == 'vagrant':
        vagrant_push(paths, appid, vercode, recursive, root)
    elif virt_container_type == 'podman':
        podman_push(paths, appid, vercode, recursive, root)

    # fix permissions of pushed files
    common.inside_exec(
        appid,
        vercode,
        [
            'sudo',
            'chown',
            '-R',
            'vagrant:vagrant',
            '/home/vagrant',
        ],
        virt_container_type=virt_container_type,
        verbose=verbose,
    )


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


def vmpush(appid, vercode, virt_container_type="vagrant", verbose=False):
    if virt_container_type == "podman":
        push_wrapper(
            ['build', 'build/extlib', 'build/srclib'],
            appid,
            vercode,
            virt_container_type,
            recursive=False,
            verbose=verbose,
        )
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
            # root=True,  # this won't work since we're already locked out of root in vagrant VMs
            # TODO: split into separate subcommand?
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
        vmpush(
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
