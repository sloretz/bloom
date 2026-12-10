import os
import subprocess

from ..utils.common import in_temporary_directory
from ..utils.common import user


def test_bloom_release_dash_h():
    assert 0 == user('bloom-release -h'), "Exited with non-zero status."


@in_temporary_directory
def test_bloom_release_requires_repo_outside_git(directory=None):
    ret = user('bloom-release --rosdistro melodic', directory=directory, auto_assert=False)
    assert ret != 0, "Expected non-zero exit when repository is omitted outside a git repo."


@in_temporary_directory
def test_bloom_release_push_ssh_mutually_exclusive(directory=None):
    ret = user(
        'bloom-release foo --rosdistro melodic --push-ssh '
        '--override-release-repository-push-url git@github.com:org/foo-release.git',
        directory=directory,
        auto_assert=False,
    )
    assert ret != 0, "Expected non-zero exit when --push-ssh and --override-release-repository-push-url are combined."


@in_temporary_directory
def test_bloom_release_infers_repo_from_origin(directory=None):
    repo_dir = os.path.join(directory, 'Fast-CDR')
    os.makedirs(repo_dir)
    subprocess.check_call(['git', 'init', '-b', 'master'], cwd=repo_dir)
    subprocess.check_call(
        ['git', 'remote', 'add', 'origin', 'git@github.com:eProsima/Fast-CDR.git'],
        cwd=repo_dir,
    )

    rosdistro_dir = os.path.join(directory, 'rosdistro')
    os.makedirs(os.path.join(rosdistro_dir, 'lyrical'))
    release_repo = os.path.join(directory, 'fastcdr-release')
    os.makedirs(release_repo)
    subprocess.check_call(['git', 'init', '-b', 'master'], cwd=release_repo)
    subprocess.check_call(['git', 'config', 'user.email', 'test@example.com'], cwd=release_repo)
    subprocess.check_call(['git', 'config', 'user.name', 'Test User'], cwd=release_repo)
    with open(os.path.join(release_repo, 'tracks.yaml'), 'w') as f:
        f.write("tracks:\n  lyrical:\n    ros_distro: lyrical\n")
    subprocess.check_call(['git', 'add', 'tracks.yaml'], cwd=release_repo)
    subprocess.check_call(['git', 'commit', '-m', 'init'], cwd=release_repo)

    with open(os.path.join(rosdistro_dir, 'index-v4.yaml'), 'w') as f:
        f.write(
            "distributions:\n"
            "  lyrical:\n"
            "    distribution: [lyrical/distribution.yaml]\n"
            "    distribution_status: active\n"
            "    distribution_type: ros2\n"
            "    python_version: 3\n"
            "type: index\n"
            "version: 4\n"
        )
    with open(os.path.join(rosdistro_dir, 'lyrical', 'distribution.yaml'), 'w') as f:
        f.write(
            "release_platforms:\n"
            "  ubuntu:\n"
            "  - resolute\n"
            "repositories:\n"
            "  fastcdr:\n"
            "    release:\n"
            "      url: file://{0}\n"
            "    source:\n"
            "      type: git\n"
            "      url: https://github.com/eProsima/Fast-CDR.git\n"
            "      version: 2.x\n"
            "type: distribution\n"
            "version: 2\n".format(release_repo)
        )

    env = dict(os.environ)
    env['ROSDISTRO_INDEX_URL'] = 'file://' + os.path.join(rosdistro_dir, 'index-v4.yaml')
    ret, out, err = user(
        'bloom-release --rosdistro lyrical --list-tracks',
        directory=repo_dir,
        auto_assert=False,
        return_io=True,
        env=env,
    )
    assert ret == 0, "Expected 0 exit, got {0}: {1}\n{2}".format(ret, out, err)
    assert "Inferred repository 'fastcdr'" in out + err
    assert 'lyrical' in out + err
