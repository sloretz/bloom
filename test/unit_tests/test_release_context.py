import os
import subprocess
from unittest.mock import patch

import pytest
import yaml
from rosdistro import DistributionFile

from bloom.config import DEFAULT_TEMPLATE
from bloom.config import PromptEntry
from bloom.config import write_tracks_dict_raw
from bloom.git import get_remote_url
from bloom.release_context import ReleaseContextError
from bloom.release_context import git_url_to_ssh
from bloom.release_context import infer_repository_from_origin
from bloom.release_context import normalize_git_url
from bloom.release_context import resolve_repository

from ..utils.common import bloom_answer
from ..utils.common import in_temporary_directory


def _make_distribution_file(distro='lyrical'):
    return DistributionFile(distro, {
        'type': 'distribution',
        'version': 2,
        'repositories': {
            'fastcdr': {
                'source': {
                    'type': 'git',
                    'url': 'https://github.com/eProsima/Fast-CDR.git',
                    'version': '2.x',
                },
                'release': {
                    'url': 'https://github.com/ros2-gbp/fastcdr-release.git',
                },
            },
            'rclcpp': {
                'source': {
                    'type': 'git',
                    'url': 'https://github.com/ros2/rclcpp.git',
                    'version': 'rolling',
                },
                'doc': {
                    'type': 'git',
                    'url': 'https://github.com/ros2/rclcpp-docs.git',
                    'version': 'rolling',
                },
            },
            'behaviortree_cpp_v3': {
                'source': {
                    'type': 'git',
                    'url': 'https://github.com/BehaviorTree/BehaviorTree.CPP.git',
                    'version': 'v3',
                },
            },
            'behaviortree_cpp_v4': {
                'source': {
                    'type': 'git',
                    'url': 'https://github.com/BehaviorTree/BehaviorTree.CPP.git',
                    'version': 'v4',
                },
            },
        },
    })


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


def test_normalize_git_url():
    expected = ('network', 'github.com', 'ros2/rclcpp')
    variants = [
        'https://github.com/ros2/rclcpp.git',
        'https://github.com/ros2/rclcpp',
        'https://github.com/ros2/rclcpp/',
        'http://github.com/ros2/rclcpp.git',
        'https://token:x-oauth-basic@github.com/ros2/rclcpp.git',
        'git@github.com:ros2/rclcpp.git',
        'git@github.com:ros2/rclcpp',
        'ssh://git@github.com/ros2/rclcpp.git',
        'ssh://git@github.com:22/ros2/rclcpp.git',
        'git://github.com/ros2/rclcpp.git',
    ]
    for url in variants:
        assert normalize_git_url(url) == expected

    assert normalize_git_url('https://gitlab.com/group/sub/repo.git') == (
        'network', 'gitlab.com', 'group/sub/repo'
    )
    assert normalize_git_url('git@gitlab.com:group/sub/repo.git') == (
        'network', 'gitlab.com', 'group/sub/repo'
    )
    assert normalize_git_url('file:///tmp/my_repo.git') == ('local', '', '/tmp/my_repo')
    assert normalize_git_url('file:///tmp/my_repo') == ('local', '', '/tmp/my_repo')
    assert normalize_git_url('') is None
    assert normalize_git_url(None) is None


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


def test_infer_repository_from_origin():
    df = _make_distribution_file('lyrical')

    assert infer_repository_from_origin(
        'https://github.com/eProsima/Fast-CDR.git', df, 'lyrical'
    ) == 'fastcdr'
    assert infer_repository_from_origin(
        'git@github.com:eProsima/Fast-CDR.git', df, 'lyrical'
    ) == 'fastcdr'
    assert infer_repository_from_origin(
        'https://github.com/eprosima/fast-cdr', df, 'lyrical'
    ) == 'fastcdr'
    assert infer_repository_from_origin(
        'git@github.com:ros2-gbp/fastcdr-release.git', df, 'lyrical'
    ) == 'fastcdr'
    assert infer_repository_from_origin(
        'https://github.com/ros2/rclcpp-docs.git', df, 'lyrical'
    ) == 'rclcpp'

    with pytest.raises(ReleaseContextError, match="lyrical"):
        infer_repository_from_origin('https://github.com/ros2/unknown.git', df, 'lyrical')

    with pytest.raises(ReleaseContextError, match="behaviortree_cpp_v3, behaviortree_cpp_v4"):
        infer_repository_from_origin(
            'https://github.com/BehaviorTree/BehaviorTree.CPP.git', df, 'lyrical'
        )


@in_temporary_directory
def test_get_remote_url_and_resolve_repository(directory=None):
    non_git = os.path.join(directory, 'plain')
    os.makedirs(non_git)
    assert get_remote_url('origin', directory=non_git) is None

    no_origin = os.path.join(directory, 'no_origin')
    _init_git_repo(no_origin)
    assert get_remote_url('origin', directory=no_origin) is None

    repo_dir = os.path.join(directory, 'fast_cdr_repo')
    _init_git_repo(repo_dir, remotes={
        'origin': 'git@github.com:eProsima/Fast-CDR.git',
        'upstream': 'https://github.com/eProsima/Fast-CDR.git',
    })
    sub_dir = os.path.join(repo_dir, 'nested', 'dir')
    os.makedirs(sub_dir)
    assert get_remote_url('origin', directory=repo_dir) == 'git@github.com:eProsima/Fast-CDR.git'
    assert get_remote_url('origin', directory=sub_dir) == 'git@github.com:eProsima/Fast-CDR.git'

    df = _make_distribution_file('lyrical')
    called_distros = []

    def fake_get_distro(distro):
        called_distros.append(distro)
        return df

    with bloom_answer(bloom_answer.ASSERT_NO_QUESTION):
        repo, origin = resolve_repository(
            'explicit_pkg', 'lyrical', directory=non_git, get_distribution_file_fn=fake_get_distro
        )
        assert repo == 'explicit_pkg'
        assert origin is None
        assert called_distros == []

        repo, origin = resolve_repository(
            None, 'lyrical', directory=sub_dir, get_distribution_file_fn=fake_get_distro
        )
        assert repo == 'fastcdr'
        assert origin == 'git@github.com:eProsima/Fast-CDR.git'
        assert called_distros == ['lyrical']

        with pytest.raises(ReleaseContextError):
            resolve_repository(None, 'lyrical', directory=non_git, get_distribution_file_fn=fake_get_distro)
        with pytest.raises(ReleaseContextError):
            resolve_repository(None, 'lyrical', directory=no_origin, get_distribution_file_fn=fake_get_distro)


@in_temporary_directory
def test_release_cli_infers_repo_and_handles_push_ssh(directory=None):
    import bloom.commands.release as release_cmd

    repo_dir = os.path.join(directory, 'rclcpp')
    _init_git_repo(repo_dir, remotes={'origin': 'https://github.com/ros2/rclcpp.git'})
    plain_dir = os.path.join(directory, 'not_a_repo')
    os.makedirs(plain_dir)
    unknown_dir = os.path.join(directory, 'unknown_repo')
    _init_git_repo(unknown_dir, remotes={'origin': 'https://github.com/ros2/not_in_lyrical.git'})

    df = _make_distribution_file('lyrical')

    with bloom_answer(bloom_answer.ASSERT_NO_QUESTION):
        with patch('bloom.release_context.get_distribution_file', return_value=df) as mock_df:
            with patch.object(release_cmd, 'perform_release') as mock_perform:
                orig = os.getcwd()
                try:
                    os.chdir(repo_dir)
                    release_cmd.main(['--rosdistro', 'lyrical', '--push-ssh', '--pretend'])
                finally:
                    os.chdir(orig)
                mock_df.assert_called_once_with('lyrical')
                mock_perform.assert_called_once_with(
                    'rclcpp', 'lyrical', 'lyrical', False, True, True, False, None, None, push_ssh=True
                )

            with patch.object(release_cmd, 'list_tracks') as mock_list:
                orig = os.getcwd()
                try:
                    os.chdir(repo_dir)
                    release_cmd.main(['--rosdistro', 'lyrical', '--list-tracks'])
                finally:
                    os.chdir(orig)
                mock_list.assert_called_once_with('rclcpp', 'lyrical', None)

            orig = os.getcwd()
            try:
                os.chdir(plain_dir)
                with pytest.raises(SystemExit):
                    release_cmd.main(['--rosdistro', 'lyrical'])
            finally:
                os.chdir(orig)

            orig = os.getcwd()
            try:
                os.chdir(unknown_dir)
                with pytest.raises(SystemExit):
                    release_cmd.main(['--rosdistro', 'lyrical'])
            finally:
                os.chdir(orig)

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
    assert get_remote_url('origin', directory=repo_dir) == 'git@github.com:ros2-gbp/rclcpp-release.git'
    tracks_yaml = subprocess.check_output(['git', 'show', 'master:tracks.yaml'], cwd=repo_dir, text=True)
    parsed = yaml.safe_load(tracks_yaml)
    assert parsed['tracks']['lyrical']['release_repo_url'] is None
    assert 'release_repo_url' not in parsed
