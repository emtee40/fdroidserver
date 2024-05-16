#!/usr/bin/env python3

import os
import unittest

from pathlib import Path
from unittest import mock, skipUnless

from fdroidserver import common, exception, up
from .testcommon import mkdtemp, APPID_VERCODE


class UpTest(unittest.TestCase):
    basedir = Path(__file__).resolve().parent

    def setUp(self):
        self._td = mkdtemp()
        self.testdir = self._td.name
        os.chdir(self.testdir)

    def tearDown(self):
        self._td.cleanup()
        common.config = None


class Up_main(UpTest):
    def setUp(self):
        super().setUp()
        common.config = dict()

    @skipUnless(os.path.isdir('/run/podman'), 'Requires Podman to run.')
    @mock.patch('sys.argv', ['fdroid up', APPID_VERCODE])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.up.run_podman')
    def test_podman(self, run_podman, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'podman'
        up.main()
        run_podman.assert_called_once()

    @mock.patch('sys.argv', ['fdroid up', APPID_VERCODE])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.up.run_vagrant')
    def test_vagrant(self, run_vagrant, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'vagrant'
        up.main()
        run_vagrant.assert_called_once()


@skipUnless(os.path.isdir('/run/podman'), 'Requires Podman to run.')
class Up_run_podman(UpTest):
    def setUp(self):
        try:
            common.get_podman_container(APPID_VERCODE)
        except exception.BuildException as e:
            self.skipTest(f'Requires Podman container {APPID_VERCODE} to run: {e}')
        super().setUp()

    def test_no_existing(self, get_default_cachedir):
        appid_vercode = APPID_VERCODE
        up.run_podman(appid_vercode)

    def test_existing(self, get_default_cachedir):
        up.run_podman(APPID_VERCODE)
        with self.assertRaises(SystemExit):
            up.run_podman(APPID_VERCODE)


class Up_run_vagrant(UpTest):
    def setUp(self):
        self._td = mkdtemp()
        self.testdir = self._td.name
        os.chdir(self.testdir)

    def tearDown(self):
        self._td.cleanup()

    @mock.patch('vagrant.Vagrant', mock.Mock())
    @mock.patch('fdroidserver.common.get_default_cachedir')
    def test_no_existing(self, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        appid_vercode = APPID_VERCODE
        up.run_vagrant(appid_vercode, 1, 1)
        self.assertTrue((Path(self.testdir) / 'buildserver' / appid_vercode).exists())

    @mock.patch('vagrant.Vagrant', mock.Mock())
    @mock.patch('fdroidserver.common.get_default_cachedir')
    def test_existing(self, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        up.run_vagrant(APPID_VERCODE, 1, 1)
        with self.assertRaises(SystemExit):
            up.run_vagrant(APPID_VERCODE, 1, 1)
