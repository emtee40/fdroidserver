#!/usr/bin/env python3

import os
import unittest

from pathlib import Path
from unittest import mock, skipUnless

from fdroidserver import common, exception, pull
from .testcommon import mkdtemp


class PullTest(unittest.TestCase):
    basedir = Path(__file__).resolve().parent

    def setUp(self):
        self._td = mkdtemp()
        self.testdir = self._td.name
        os.chdir(self.testdir)
        common.config = dict()

    def tearDown(self):
        self._td.cleanup()
        common.config = None


class Pull_main(PullTest):
    @mock.patch('sys.argv', ['fdroid up', 'com.example:123'])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.pull.podman_pull')
    def test_podman(self, podman_pull, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'podman'
        pull.main()
        podman_pull.assert_called_once()

    @mock.patch('sys.argv', ['fdroid up', 'com.example:123'])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.pull.vagrant_pull')
    def test_vagrant(self, vagrant_pull, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'vagrant'
        pull.main()
        vagrant_pull.assert_called_once()


@skipUnless(os.path.isdir('/run/podman'), 'Requires Podman to run.')
class Pull_podman_pull(PullTest):
    appid_vercode = 'com.example:123'

    def setUp(self):
        try:
            common.get_podman_container(self.appid_vercode)
        except exception.BuildException as e:
            self.skipTest(f'Requires Podman container {self.appid_vercode} to run: {e}')
        super().setUp()

    def test_no_existing(self):
        with self.assertRaises(exception.BuildException):
            pull.podman_pull('should.never.exist:9999', 'unsigned/foo.apk')

    def test_existing(self):
        f = Path('buildserverid')
        self.assertFalse(f.exists())
        pull.podman_pull(self.appid_vercode, f.name)
        self.assertTrue(f.exists())


class Pull_vagrant_pull(PullTest):
    @mock.patch('vagrant.Vagrant', mock.Mock())
    @mock.patch('fdroidserver.common.get_default_cachedir')
    def test_no_existing(self, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        appid_vercode = 'com.example:123'
        pull.vagrant_pull(appid_vercode)
        self.assertTrue((Path(self.testdir) / 'buildserver' / appid_vercode).exists())

    @mock.patch('vagrant.Vagrant', mock.Mock())
    @mock.patch('fdroidserver.common.get_default_cachedir')
    def test_existing(self, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        pull.vagrant_pull('com.example:123')
        with self.assertRaises(SystemExit):
            pull.vagrant_pull('com.example:123')


class Pull_make_file_list(PullTest):
    def setUp(self):
        super().setUp()
        os.mkdir('metadata')
        self.appid = 'com.example'
        self.versionCode = 1
        self.appid_vercode = f'{self.appid}:{self.versionCode}'

    def test_implied(self):
        Path(f'metadata/{self.appid}.yml').write_text(
            f"""Builds: [versionCode: {self.versionCode}]"""
        )
        self.assertEqual(
            [
                f'unsigned/{self.appid}_{self.versionCode}.apk',
                f'unsigned/{self.appid}_{self.versionCode}_src.tar.gz',
            ],
            pull.make_file_list(self.appid_vercode),
        )

    def test_gradle(self):
        Path(f'metadata/{self.appid}.yml').write_text(
            f"""Builds:
                      - versionCode: {self.versionCode}
                        gradle: fdroid
            """
        )
        self.assertEqual(
            [
                f'unsigned/{self.appid}_{self.versionCode}.apk',
                f'unsigned/{self.appid}_{self.versionCode}_src.tar.gz',
            ],
            pull.make_file_list(self.appid_vercode),
        )

    def test_raw(self):
        ext = 'foo'
        Path(f'metadata/{self.appid}.yml').write_text(
            f"""Builds:
              - versionCode: {self.versionCode}
                versionName: 1.0
                commit: cafebabe123
                output: path/to/output.{ext}
            """
        )
        self.assertEqual(
            [
                f'unsigned/{self.appid}_{self.versionCode}.{ext}',
                f'unsigned/{self.appid}_{self.versionCode}_src.tar.gz',
            ],
            pull.make_file_list(self.appid_vercode),
        )
