#!/usr/bin/env python3

import os
import unittest

from pathlib import Path
from unittest import mock, skipUnless

from fdroidserver import common, exception, push
from .testcommon import mkdtemp


class PushTest(unittest.TestCase):
    basedir = Path(__file__).resolve().parent

    def setUp(self):
        self._td = mkdtemp()
        self.testdir = self._td.name
        os.chdir(self.testdir)
        common.config = dict()

    def tearDown(self):
        self._td.cleanup()
        common.config = None


class Push_main(PushTest):
    @mock.patch('sys.argv', ['fdroid push', 'foo', 'com.example:123'])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.push.podman_push')
    def test_podman(self, podman_push, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'podman'
        push.main()
        podman_push.assert_called_once()

    @mock.patch('sys.argv', ['fdroid push', 'foo', 'com.example:123'])
    @mock.patch('fdroidserver.common.get_default_cachedir')
    @mock.patch('fdroidserver.push.vagrant_push')
    def test_vagrant(self, vagrant_push, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        common.config['virt_container_type'] = 'vagrant'
        push.main()
        vagrant_push.assert_called_once()


@skipUnless(os.path.isdir('/run/podman'), 'Requires Podman to run.')
class Push_podman_push(PushTest):
    def test_no_existing_container(self):
        appid = 'should.never.exist'
        f = Path(f'metadata/{appid}.yml')
        f.parent.mkdir()
        f.write_text(f.name)
        with self.assertRaises(exception.BuildException):
            push.podman_push(f, f'{appid}:9999')

    def test_bad_absolute_path(self):
        with self.assertRaises(exception.BuildException):
            push.podman_push('/etc/passwd', 'com.example:123')

    def test_bad_relative_path(self):
        with self.assertRaises(ValueError):
            push.podman_push('../../etc/passwd', 'com.example:123')

    def test_existing(self):
        appid = 'com.example'
        f = Path(f'metadata/{appid}.yml')
        f.parent.mkdir()
        f.write_text(f.name)
        push.podman_push(f, f'{appid}:123')


class Push_vagrant_push(PushTest):
    @mock.patch('vagrant.Vagrant', mock.Mock())
    @mock.patch('fdroidserver.common.get_default_cachedir')
    def test_no_existing(self, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        appid_vercode = 'com.example:123'
        push.vagrant_push(appid_vercode)
        self.assertTrue((Path(self.testdir) / 'buildserver' / appid_vercode).exists())

    @mock.patch('vagrant.Vagrant', mock.Mock())
    @mock.patch('fdroidserver.common.get_default_cachedir')
    def test_existing(self, get_default_cachedir):
        get_default_cachedir.return_value = self.testdir
        push.vagrant_push('com.example:123')
        with self.assertRaises(SystemExit):
            push.vagrant_push('com.example:123')
