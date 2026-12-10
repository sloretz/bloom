import os
import subprocess
from unittest.mock import patch

import pytest
import yaml

from bloom.commands.release import _perform_release
from bloom.commands.release import apply_track_updates
from bloom.commands.release import build_push_command
from bloom.commands.release import format_release_summary
from bloom.commands.release import format_track_version
from bloom.commands.release import push_with_force_prompt
from bloom.commands.release import resolve_push_url
from bloom.config import DEFAULT_TEMPLATE
from bloom.config import PromptEntry
from bloom.config import get_tracks_dict_raw
from bloom.config import write_tracks_dict_raw

from ..utils.common import bloom_answer
from ..utils.common import in_temporary_directory


def test_format_track_version():
    assert format_track_version({}) == 'null'
    assert format_track_version({'last_version': '1.0.0'}) == 'null'
    assert format_track_version({'last_version': '1.0.0', 'release_inc': 2}) == '1.0.0-2'


def test_format_release_summary():
    msg = format_release_summary(
        repository='my_repo',
        distro='lyrical',
        version='1.2.0-1',
        old_version='1.1.0-1',
        package_names=['pkg_b', 'pkg_a'],
        ignored_packages=['pkg_ignored'],
        upstream_repo_url='https://github.com/org/my_repo.git',
        release_repo_url='https://github.com/ros2-gbp/my_repo-release.git',
        rosdistro_version='1.1.0-1',
        tool_versions={
            'bloom_v': '0.14.4',
            'catkin_pkg_v': '1.0.0',
            'rosdep_v': '0.25.0',
            'rosdistro_v': '0.9.0',
            'vcstools_v': '0.1.42',
        },
        cmd='bloom-release my_repo --rosdistro lyrical',
        date_str='Thu, 10 Dec 2026 00:00:00 -0000',
    )
    assert '## my_repo (lyrical) - 1.2.0-1' in msg
    assert '- `pkg_a`\n- `pkg_b`\n' in msg
    assert '- `pkg_ignored`\n' in msg
    assert '- old version: `1.1.0-1`' in msg
    assert '- new version: `1.2.0-1`' in msg

    single = format_release_summary(
        repository='single_repo',
        distro='lyrical',
        version='0.1.0-1',
        old_version='null',
        package_names=['single_pkg'],
        ignored_packages=[],
        upstream_repo_url='https://github.com/org/single_repo.git',
        release_repo_url='unknown',
        rosdistro_version=None,
        tool_versions={
            'bloom_v': '0.14.4',
            'catkin_pkg_v': '1.0.0',
            'rosdep_v': '0.25.0',
            'rosdistro_v': '0.9.0',
            'vcstools_v': '0.1.42',
        },
        cmd='bloom-release single_repo --rosdistro lyrical',
        date_str='Thu, 10 Dec 2026 00:00:00 -0000',
    )
    assert 'The `single_pkg` package was released.' in single
    assert '- rosdistro version: `null`' in single


def test_resolve_push_url():
    assert resolve_push_url() == (None, False, [])
    assert resolve_push_url(track_push_url='https://github.com/fork/pkg-release.git') == (
        'https://github.com/fork/pkg-release.git',
        False,
        [],
    )

    push_url, persist, warnings = resolve_push_url(
        track_push_url='https://github.com/old/pkg-release.git',
        override_release_repository_url='https://github.com/override/pkg-release.git',
    )
    assert (push_url, persist) == (None, False)
    assert len(warnings) == 1

    push_url, persist, warnings = resolve_push_url(
        track_push_url='https://github.com/old/pkg-release.git',
        override_release_repository_push_url='git@github.com:org/pkg-release.git',
    )
    assert (push_url, persist) == ('git@github.com:org/pkg-release.git', True)
    assert len(warnings) == 1

    push_url, persist, warnings = resolve_push_url(
        push_ssh=True,
        release_repo_url='https://github.com/ros2-gbp/pkg-release.git',
    )
    assert (push_url, persist) == ('git@github.com:ros2-gbp/pkg-release.git', False)
    assert warnings == []

    push_url, persist, warnings = resolve_push_url(
        track_push_url='https://github.com/old/pkg-release.git',
        override_release_repository_url='https://github.com/sloretz/pkg-release.git',
        push_ssh=True,
        release_repo_url='https://github.com/ros2-gbp/pkg-release.git',
    )
    assert (push_url, persist) == ('git@github.com:sloretz/pkg-release.git', False)
    assert len(warnings) == 1

    push_url, persist, warnings = resolve_push_url(
        track_push_url='https://github.com/fork/pkg-release.git',
        push_ssh=True,
        release_repo_url='https://github.com/ros2-gbp/pkg-release.git',
    )
    assert (push_url, persist) == ('git@github.com:fork/pkg-release.git', False)
    assert warnings == []


def test_apply_track_updates():
    original = {'tracks': {'lyrical': {'ros_distro': 'lyrical', 'release_repo_url': None}}}
    updated = apply_track_updates(
        original,
        'lyrical',
        {'ros_distro': 'lyrical', 'release_repo_url': None, 'extra': 1},
        persisted_push_url='git@github.com:org/pkg-release.git',
    )
    assert 'extra' not in original['tracks']['lyrical']
    assert 'release_repo_url' not in original
    assert updated['tracks']['lyrical']['extra'] == 1
    assert updated['release_repo_url'] == 'git@github.com:org/pkg-release.git'


def test_build_push_command():
    assert build_push_command(['--all']) == ['git', 'push', '--all']
    assert build_push_command(['--all'], pretend=True) == ['git', 'push', '--all', '--dry-run']
    assert build_push_command(['--tags'], pretend=True, force=True) == [
        'git', 'push', '--tags', '--dry-run', '--force'
    ]


def test_push_with_force_prompt():
    calls = []

    def fail_then_pass(cmd):
        calls.append(cmd)
        if '--force' not in cmd:
            raise subprocess.CalledProcessError(1, cmd)

    with patch('bloom.commands.release.subprocess.check_call', side_effect=fail_then_pass):
        with bloom_answer(['y']):
            push_with_force_prompt(['--all'], 'changes', pretend=False)

    assert calls == [
        ['git', 'push', '--all'],
        ['git', 'push', '--all', '--force'],
    ]

    with patch(
        'bloom.commands.release.subprocess.check_call',
        side_effect=subprocess.CalledProcessError(1, ['git', 'push', '--tags']),
    ):
        with bloom_answer(['n']):
            with pytest.raises(SystemExit):
                push_with_force_prompt(['--tags'], 'tags', pretend=False)


@in_temporary_directory
def test_perform_release_orchestrates_steps_without_mutating_tracks(directory=None):
    import bloom.commands.release as release_cmd

    repo_dir = os.path.join(directory, 'rclcpp-release')
    os.makedirs(repo_dir)
    subprocess.check_call(['git', 'init', '-b', 'master'], cwd=repo_dir)
    subprocess.check_call(
        ['git', 'remote', 'add', 'origin', 'https://github.com/ros2-gbp/rclcpp-release.git'],
        cwd=repo_dir,
    )
    subprocess.check_call(['git', 'config', 'user.email', 'test@example.com'], cwd=repo_dir)
    subprocess.check_call(['git', 'config', 'user.name', 'Test User'], cwd=repo_dir)

    track = {}
    for k, v in DEFAULT_TEMPLATE.items():
        track[k] = v.default if isinstance(v, PromptEntry) else v
    track['name'] = 'upstream'
    track['vcs_uri'] = 'https://github.com/ros2/rclcpp.git'
    track['devel_branch'] = 'rolling'
    track['ros_distro'] = 'lyrical'
    track['release_repo_url'] = None
    tracks_dict = {'tracks': {'lyrical': track}}

    orig = os.getcwd()
    try:
        os.chdir(repo_dir)
        subprocess.check_call(['git', 'commit', '--allow-empty', '-m', 'init'])
        write_tracks_dict_raw(tracks_dict, 'init tracks')

        recorded_calls = []

        def fake_check_call(cmd, *args, **kwargs):
            recorded_calls.append(cmd)
            if isinstance(cmd, list) and cmd[:3] == ['git', 'remote', 'set-url']:
                subprocess.run(cmd, check=True)
            return 0

        with patch.object(release_cmd.subprocess, 'check_call', side_effect=fake_check_call):
            with patch.object(release_cmd, 'write_release_summary') as mock_summary:
                _perform_release(
                    'rclcpp', 'lyrical', 'lyrical', False, True, tracks_dict,
                    old_version='1.0.0-1',
                    push_url='git@github.com:ros2-gbp/rclcpp-release.git',
                    persist_push_url=False,
                )

        mock_summary.assert_called_once_with('lyrical', 'rclcpp', 'lyrical', old_version='1.0.0-1')
        assert ['git', 'remote', 'set-url', 'origin', 'git@github.com:ros2-gbp/rclcpp-release.git'] in recorded_calls
        assert ['git', 'push', 'origin', 'master', '--dry-run'] in recorded_calls
        assert ['git-bloom-release', 'lyrical', '--pretend'] in recorded_calls
        assert ['git', 'push', '--all', '--dry-run'] in recorded_calls
        assert ['git', 'push', '--tags', '--dry-run'] in recorded_calls

        tracks_yaml = subprocess.check_output(['git', 'show', 'master:tracks.yaml'], text=True)
        parsed = yaml.safe_load(tracks_yaml)
        assert parsed['tracks']['lyrical']['release_repo_url'] is None
        assert 'release_repo_url' not in parsed
    finally:
        os.chdir(orig)
