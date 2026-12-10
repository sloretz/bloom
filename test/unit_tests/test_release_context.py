import os
import subprocess
from unittest.mock import patch

import pytest
import yaml

from bloom.config import DEFAULT_TEMPLATE
from bloom.config import PromptEntry
from bloom.config import write_tracks_dict_raw
from bloom.release_context import ReleaseContextError
from bloom.release_context import git_url_to_ssh

from ..utils.common import in_temporary_directory


def _init_git_repo(path, remotes=None):
    os.makedirs(path, exist_ok=True)
    subprocess.check_call(
        ['git', 'init', '-b', 'master'], cwd=path, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    for name, url in (remotes or {}).items():
        subprocess.check_call(
            ['git', 'remote', 'add', name, url],
            cwd=path,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )


def test_git_url_to_ssh():
    assert git_url_to_ssh('https://github.com/ros2-gbp/rclcpp-release.git') == (
        'git@github.com:ros2-gbp/rclcpp-release.git'
    )
    assert git_url_to_ssh('https://github.com/ros2-gbp/rclcpp-release') == (
        'git@github.com:ros2-gbp/rclcpp-release.git'
    )
    assert git_url_to_ssh('https://github.com/ros2-gbp/rclcpp-release/') == (
        'git@github.com:ros2-gbp/rclcpp-release.git'
    )
    assert git_url_to_ssh('https://user:token@github.com/ros2-gbp/rclcpp-release.git') == (
        'git@github.com:ros2-gbp/rclcpp-release.git'
    )
    assert git_url_to_ssh('https://gitlab.com/group/sub/repo.git') == (
        'git@gitlab.com:group/sub/repo.git'
    )
    assert git_url_to_ssh('git@github.com:ros2-gbp/rclcpp-release.git') == (
        'git@github.com:ros2-gbp/rclcpp-release.git'
    )
    assert git_url_to_ssh('ssh://git@github.com/ros2-gbp/rclcpp-release.git') == (
        'ssh://git@github.com/ros2-gbp/rclcpp-release.git'
    )

    for bad in ('', None, 'file:///tmp/repo', 'https://example.com:8443/org/repo.git'):
        with pytest.raises(ReleaseContextError):
            git_url_to_ssh(bad)


def test_release_cli_push_ssh():
    import bloom.commands.release as release_cmd

    with patch.object(release_cmd, 'perform_release') as mock_perform:
        release_cmd.main(['rclcpp', '--rosdistro', 'lyrical', '--push-ssh', '--pretend'])
        mock_perform.assert_called_once_with(
            'rclcpp', 'lyrical', 'lyrical', False, True, True, False, None, None, push_ssh=True
        )

    with pytest.raises(SystemExit):
        release_cmd.main([
            'rclcpp', '--rosdistro', 'lyrical',
            '--push-ssh', '--override-release-repository-push-url', 'git@github.com:x/y.git',
        ])


@in_temporary_directory
def test_perform_release_push_ssh_is_ephemeral(directory=None):
    import bloom.commands.release as release_cmd

    repo_dir = os.path.join(directory, 'rclcpp-release')
    _init_git_repo(repo_dir, remotes={'origin': 'https://github.com/ros2-gbp/rclcpp-release.git'})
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
    finally:
        os.chdir(orig)

    class FakeReleaseRepo:
        def get_path(self):
            return repo_dir

        def get_url(self):
            return 'https://github.com/ros2-gbp/rclcpp-release.git'

    recorded_calls = []

    def fake_check_call(cmd, *args, **kwargs):
        recorded_calls.append(cmd)
        if isinstance(cmd, list) and cmd[:3] == ['git', 'remote', 'set-url']:
            subprocess.run(cmd, check=True)
        return 0

    with patch.object(release_cmd, 'get_release_repo', return_value=FakeReleaseRepo()):
        with patch.object(release_cmd.subprocess, 'check_call', side_effect=fake_check_call):
            with patch.object(release_cmd, 'write_release_summary'):
                release_cmd.perform_release(
                    'rclcpp', 'lyrical', 'lyrical',
                    False, False, True, False,
                    None, None, push_ssh=True,
                )

    assert ['git', 'remote', 'set-url', 'origin', 'git@github.com:ros2-gbp/rclcpp-release.git'] in recorded_calls
    remote_url = subprocess.check_output(
        ['git', 'remote', 'get-url', 'origin'], cwd=repo_dir, text=True
    ).strip()
    assert remote_url == 'git@github.com:ros2-gbp/rclcpp-release.git'
    tracks_yaml = subprocess.check_output(['git', 'show', 'master:tracks.yaml'], cwd=repo_dir, text=True)
    parsed = yaml.safe_load(tracks_yaml)
    assert parsed['tracks']['lyrical']['release_repo_url'] is None
    assert 'release_repo_url' not in parsed
